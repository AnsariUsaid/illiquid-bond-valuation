"""The whole pipeline in one place: input files in, scorecard and valuations out.

    load + check files -> fit daily curves -> trade prices to spreads
    -> walk-forward backtest (scorecard, and a calibrator warmed on all history)
    -> value every bond on the valuation date with calibrated price ranges
"""

import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from illiquid.curves import CurveHistory, fit_curve_history
from illiquid.data import load_market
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
    "model_bps", "company_bps", "own_gap_bps", "days_since_trade", "trust", "calibrated",
]


@dataclass
class RunResult:
    valuations: pd.DataFrame
    backtest: BacktestResult
    metrics: dict
    data_report: str


def run_pipeline(data_dir: str | Path, as_of: str | None = None) -> RunResult:
    """Run everything on the three CSV files in `data_dir`.

    as_of: value bonds on this date using only data from before it. By default the
    valuation date is the business day after the last curve date, so every trade counts.
    """
    data_dir = Path(data_dir)
    market = load_market(data_dir)
    curves = fit_curve_history(market.curve_points)

    if as_of is not None:
        value_date = pd.Timestamp(as_of)
        earlier = [d for d in curves.dates if pd.Timestamp(d) < value_date]
        if not earlier:
            raise ValueError(f"no risk-free curve before {as_of}")
        curves = CurveHistory({d: curves.curve_on(d) for d in earlier})
    else:
        value_date = pd.Timestamp(curves.dates[-1]) + pd.offsets.BDay(1)

    spread_trades, skipped = add_trade_spreads(market.trades, market.bonds, curves)
    spread_trades = spread_trades[spread_trades["trade_date"] < value_date]

    truth = None
    if (data_dir / TRUTH_FILE).exists():
        truth = pd.read_csv(data_dir / TRUTH_FILE, parse_dates=["date"])
        truth = truth[truth["date"] < value_date]

    backtest = run_backtest(market.bonds, spread_trades, curves, truth)

    estimator = fit_estimator(spread_trades, value_date)
    table = estimate_spreads(estimator, market.bonds, value_date, spread_trades)
    valuations = add_price_ranges(
        table, market.bonds, value_date, curves.curve_on(value_date.date()),
        backtest.calibrator.multipliers(), backtest.calibrator.is_calibrated,
    )
    details = market.bonds.set_index("bond_id")[["issuer_id", "rating", "sector"]]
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
        "range_multipliers": {f"{round(k * 100)}": round(v, 4) for k, v in backtest.calibrator.multipliers().items()},
    }

    return RunResult(valuations, backtest, metrics, market.problem_summary())


def _rounded(table: pd.DataFrame, decimals: int = 4) -> pd.DataFrame:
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
    _rounded(result.valuations).to_csv(paths[0], index=False, date_format="%Y-%m-%d")
    _rounded(result.backtest.trade_log).to_csv(paths[1], index=False, date_format="%Y-%m-%d")
    paths[2].write_text(json.dumps(result.metrics, indent=2))
    return paths
