"""The whole pipeline in one place: input files in, scorecard and valuations out.

    load + check files -> fit daily curves -> trade prices to spreads
    -> walk-forward backtest (scorecard, and one calibrator per staleness group warmed on all history)
    -> value every bond on the valuation date with calibrated price ranges
"""

import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from illiquid.curves import CurveHistory, fit_curve_history
from illiquid.data import DataError, MarketData, load_market
from illiquid.evaluation.backtest import BacktestResult, run_backtest
from illiquid.evaluation.metrics import build_metrics
from illiquid.models.estimator import estimate_spreads, fit_estimator
from illiquid.models.spreads import add_trade_spreads
from illiquid.uncertainty.intervals import add_price_ranges

TRUTH_FILE = "truth.csv"  # answer key; only present in practice data

# Columns written to valuations.csv, in reading order.
VALUATION_COLUMNS = [
    "bond_id", "issuer_id", "rating", "sector", "value_date", "price",
    "price_low_90", "price_high_90", "price_low_50", "price_high_50",
    "price_low_80", "price_high_80", "price_low_95", "price_high_95",
    "spread_bps", "spread_low_90", "spread_high_90", "trade_sd_bps",
    "model_bps", "company_bps", "own_gap_bps", "days_since_trade", "staleness_group", "range_group",
    "trust", "calibrated",
]


# The stages a run goes through, in order. The web UI shows these as live progress.
STAGES = [
    "Reading and checking the files",
    "Fitting the daily risk-free curves",
    "Turning trade prices into spreads",
    "Replaying history day by day",
    "Valuing every bond today",
]


@dataclass
class RunResult:
    valuations: pd.DataFrame
    backtest: BacktestResult
    metrics: dict
    data_report: str
    market: MarketData            # the checked input (bonds, trades, curve points, dropped rows)
    curves: CurveHistory          # fitted risk-free curves (only dates before the valuation date)
    spread_trades: pd.DataFrame   # trades with their implied spreads


def _ignore(*_args) -> None:
    pass


def run_pipeline(
    data_dir: str | Path,
    as_of: str | None = None,
    on_stage: Callable[[int, str], None] = _ignore,
    on_progress: Callable[[float], None] = _ignore,
) -> RunResult:
    """Run everything on the three CSV files in `data_dir`.

    as_of: value bonds on this date (YYYY-MM-DD) using only data from before it. A weekend or
    holiday-like date rolls forward to the next business day. By default the valuation date is
    the business day after the last curve date or the last trade, whichever is later, so every
    trade counts.
    on_stage(i, name) is called as each of STAGES starts; on_progress(0..1) reports how far
    the history replay (the slow part) has got. Both are optional and only used by the UI.
    """
    data_dir = Path(data_dir)
    on_stage(0, STAGES[0])
    market = load_market(data_dir)
    on_stage(1, STAGES[1])
    curves = fit_curve_history(market.curve_points)

    if as_of is not None:
        value_date = parse_as_of(as_of)
        earlier = [d for d in curves.dates if pd.Timestamp(d) < value_date]
        if not earlier:
            raise DataError(f"no risk-free curve before {as_of}")
        curves = CurveHistory({d: curves.curve_on(d) for d in earlier})
    else:
        # Base it on the trades too: trades after the last curve date would otherwise be cut off.
        last_day = max(pd.Timestamp(curves.dates[-1]), market.trades["trade_date"].max())
        value_date = last_day + pd.offsets.BDay(1)

    on_stage(2, STAGES[2])
    spread_trades, skipped = add_trade_spreads(market.trades, market.bonds, curves)
    spread_trades = spread_trades[spread_trades["trade_date"] < value_date]

    truth = None
    if (data_dir / TRUTH_FILE).exists():
        truth = pd.read_csv(data_dir / TRUTH_FILE, parse_dates=["date"])
        truth = truth[truth["date"] < value_date]

    on_stage(3, STAGES[3])
    backtest = run_backtest(market.bonds, spread_trades, curves, truth, on_progress=on_progress)
    if backtest.trade_log.empty:
        raise DataError("no trade could be replayed: every trade falls inside the first "
                         "warm-up month or after the valuation date. Supply a longer history.")

    on_stage(4, STAGES[4])
    estimator = fit_estimator(spread_trades, value_date)
    table = estimate_spreads(estimator, market.bonds, value_date, spread_trades, backtest.trust.trust())
    # Each group gets the ranges of its own calibrator.
    today_curve = curves.curve_on(value_date.date())
    parts = []
    for group, part in table.groupby("range_group"):
        calibrator = backtest.calibrators[group]
        parts.append(add_price_ranges(part, market.bonds, value_date, today_curve,
                                      calibrator.multipliers(), calibrator.is_calibrated))
    valuations = pd.concat(parts).sort_values("bond_id").reset_index(drop=True)
    details = market.bonds.set_index("bond_id")[["issuer_id", "rating", "sector"]]  # for the output file
    valuations = valuations.join(details, on="bond_id")[VALUATION_COLUMNS]

    metrics = build_metrics(backtest.trade_log, backtest.truth_log)
    metrics["run"] = {
        "data_dir": str(data_dir),
        "value_date": str(value_date.date()),
        "bonds_valued": int(len(valuations)),
        "trades_used": int(len(spread_trades)),
        "trades_skipped_unpriceable": skipped,
        "input_rows_dropped": len(market.problems),
        "learned_trade_noise_bps": round(estimator.trust.noise_var ** 0.5, 2),
        "learned_trust_by_staleness": {g: (None if math.isnan(t) else round(t, 3)) for g, t in backtest.trust.trust().items()},
        "range_multipliers": {
            group: {f"{round(k * 100)}": round(v, 4) for k, v in cal.multipliers().items()}
            for group, cal in backtest.calibrators.items()
        },
    }

    return RunResult(valuations, backtest, metrics, market.problem_summary(), market, curves, spread_trades)


def parse_as_of(text: str) -> pd.Timestamp:
    """The --as-of date: strict YYYY-MM-DD, moved to the next business day if it is a weekend.

    Bonds settle on business days, so a Saturday valuation really means the next Monday.
    """
    try:
        day = pd.to_datetime(text, format="%Y-%m-%d")
    except (ValueError, TypeError):
        raise DataError(f"--as-of must be a date written YYYY-MM-DD, got {text!r}") from None
    return pd.offsets.BDay().rollforward(day)


def round_numbers(table: pd.DataFrame, decimals: int = 4) -> pd.DataFrame:
    """Round only the number columns (dates and text are left as they are)."""
    table = table.copy()
    numbers = table.select_dtypes("number").columns
    table[numbers] = table[numbers].round(decimals)
    return table


def write_outputs(result: RunResult, out_dir: str | Path) -> list[Path]:
    """Save valuations.csv, predictions.csv and metrics.json. Returns the paths written."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = [out / "valuations.csv", out / "predictions.csv", out / "metrics.json"]
    round_numbers(result.valuations).to_csv(paths[0], index=False, date_format="%Y-%m-%d")
    round_numbers(result.backtest.trade_log).to_csv(paths[1], index=False, date_format="%Y-%m-%d")
    # allow_nan=False: a NaN would make the file invalid JSON, so fail loudly instead.
    paths[2].write_text(json.dumps(result.metrics, indent=2, allow_nan=False))
    return paths
