"""Walk-forward backtest: replay history day by day, exactly as if running live.

Every replayed day follows the same strict order, so the future can never leak in:

    1. GUESS   value every bond using only trades from BEFORE today
    2. REVEAL  look at today's trades and note how far off each guess was
    3. LEARN   feed each mistake to the calibrator of its group, and each (last-trade gap,
               new error) pair to the trust learner (both used from tomorrow on)

The model is retrained once a week; between retrains, new trades are still used as
each bond's "last trade". If the data includes an answer key (practice data only),
the guesses are also compared with the true spreads on answer-key dates.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from illiquid.bonds import clean_prices_from_zspreads
from illiquid.curves import CurveHistory
from illiquid.data.loader import DataError, bonds_by_id
from illiquid.models.baselines import last_price, peer_average_spread
from illiquid.models.blend import TrustLearner
from illiquid.models.estimator import estimate_spreads, fit_estimator
from illiquid.uncertainty import LEVELS, AdaptiveConformalCalibrator
from illiquid.uncertainty.groups import GROUP_NAMES, STALENESS_NAMES
from illiquid.uncertainty.intervals import level_name, mistake_score

WARM_UP_DAYS = 30        # calendar days of history before the first guess
RETRAIN_EVERY_DAYS = 5   # replayed (business) days between retrains


@dataclass
class BacktestResult:
    trade_log: pd.DataFrame   # one row per trade: our guess, ranges, baselines, and what happened
    truth_log: pd.DataFrame   # one row per bond per answer-key date (empty without an answer key)
    # One calibrator per group, warmed up on the whole history, ready for "today".
    calibrators: dict[str, AdaptiveConformalCalibrator]
    trust: TrustLearner          # trust in a last trade per staleness group, learned out of sample
    last_day: pd.Timestamp


def _price_at_spread(bond_objects, bond_id, day, curve, spread_bps) -> float:
    return float(clean_prices_from_zspreads(bond_objects[bond_id], day.date(), curve, [spread_bps / 10_000])[0])


def run_backtest(
    bonds: pd.DataFrame,
    spread_trades: pd.DataFrame,
    curves: CurveHistory,
    truth: pd.DataFrame | None = None,
    levels=LEVELS,
    on_progress=None,
) -> BacktestResult:
    """Replay every curve date after the warm-up. See the module docstring for the daily order.

    on_progress(fraction done), if given, is called after each replayed day (used by the UI).
    """
    # Replay every date that has a curve, a trade or an answer-key row. (Using curve dates alone
    # silently skipped trades on days the curve file was missing; those days use the latest
    # earlier curve, like the rest of the engine.)
    first_day = pd.Timestamp(curves.dates[0]) + pd.Timedelta(days=WARM_UP_DAYS)
    all_dates = {pd.Timestamp(d) for d in curves.dates} | {pd.Timestamp(d) for d in spread_trades["trade_date"].unique()}
    if truth is not None:
        all_dates |= {pd.Timestamp(d) for d in truth["date"].unique()}
    days = sorted(d for d in all_dates if d >= first_day)
    if not days:
        raise DataError(f"need more than {WARM_UP_DAYS} days of curve history to run a backtest")

    bond_objects = bonds_by_id(bonds)
    trades_by_day = {day: group for day, group in spread_trades.groupby("trade_date")}
    truth_by_day = {day: group for day, group in truth.groupby("date")} if truth is not None else {}

    # One calibrator per group: each group's own mistakes set its own range width.
    calibrators = {name: AdaptiveConformalCalibrator(levels=levels) for name in GROUP_NAMES}
    trust = TrustLearner(STALENESS_NAMES)
    ratings = bonds.set_index("bond_id")["rating"]
    estimator = None
    days_since_retrain = RETRAIN_EVERY_DAYS
    trade_rows, truth_rows = [], []

    for day_number, day in enumerate(days, start=1):
        if on_progress is not None:
            on_progress(day_number / len(days))
        # --- 1. GUESS (past data only) ------------------------------------------
        if days_since_retrain >= RETRAIN_EVERY_DAYS or estimator is None:
            try:
                estimator = fit_estimator(spread_trades, day)
                days_since_retrain = 0
            except ValueError:
                continue  # not enough trades yet; try again tomorrow
        days_since_retrain += 1

        guesses = estimate_spreads(estimator, bonds, day, spread_trades, trust.trust()).set_index("bond_id")
        guesses["group"] = guesses["range_group"]
        # Today's multipliers, fixed before any of today's trades are seen.
        multipliers = {name: cal.multipliers() for name, cal in calibrators.items()}
        calibrated = {name: cal.is_calibrated for name, cal in calibrators.items()}

        todays_trades = trades_by_day.get(day)
        todays_truth = truth_by_day.get(day)
        needs_baselines = todays_trades is not None or todays_truth is not None
        peer = peer_average_spread(spread_trades, bonds, day) if needs_baselines else None
        previous_price = last_price(spread_trades, day) if todays_trades is not None else None
        curve = curves.curve_on(day.date())

        # --- 2. REVEAL today's trades and score each guess ---------------------
        scores = []        # (group, score) pairs
        trust_pairs = []   # (staleness group, last-trade gap, new error) triples
        if todays_trades is not None:
            for trade in todays_trades.itertuples():
                g = guesses.loc[trade.bond_id]
                group = g["group"]
                row = {
                    "date": day, "bond_id": trade.bond_id, "rating": ratings[trade.bond_id],
                    "group": group, "calibrated": calibrated[group],
                    "actual_spread_bps": trade.spread_bps, "actual_price": trade.clean_price,
                    "guess_spread_bps": g["spread_bps"], "trade_sd_bps": g["trade_sd_bps"],
                    "days_since_trade": g["days_since_trade"], "trust": g["trust"],
                    "guess_price": _price_at_spread(bond_objects, trade.bond_id, day, curve, g["spread_bps"]),
                    "peer_spread_bps": peer[trade.bond_id],
                    "peer_price": _price_at_spread(bond_objects, trade.bond_id, day, curve, peer[trade.bond_id]),
                    "last_price": previous_price.get(trade.bond_id, np.nan),
                }
                for level in levels:
                    half_width = multipliers[group][level] * g["trade_sd_bps"]
                    row[f"half_width_bps_{level_name(level)}"] = half_width
                    row[f"inside_{level_name(level)}"] = abs(trade.spread_bps - g["spread_bps"]) <= half_width
                trade_rows.append(row)
                scores.append((group, mistake_score(trade.spread_bps, g["spread_bps"], g["trade_sd_bps"]).item()))
                if not g["suspect_last_trade"]:
                    error = trade.spread_bps - (g["model_bps"] + g["company_bps"])
                    trust_pairs.append((g["staleness_group"], g["own_gap_bps"], error))

        # Practice data only: compare with the hidden true spreads.
        if todays_truth is not None:
            for t in todays_truth.itertuples():
                if t.bond_id not in guesses.index:
                    continue
                g = guesses.loc[t.bond_id]
                group = g["group"]
                row = {
                    "date": day, "bond_id": t.bond_id, "group": group, "calibrated": calibrated[group],
                    "true_spread_bps": t.true_spread_bps, "guess_spread_bps": g["spread_bps"],
                    "peer_spread_bps": peer[t.bond_id], "days_since_trade": g["days_since_trade"],
                }
                for level in levels:
                    half_width = multipliers[group][level] * g["trade_sd_bps"]
                    row[f"inside_{level_name(level)}"] = abs(t.true_spread_bps - g["spread_bps"]) <= half_width
                truth_rows.append(row)

        # --- 3. LEARN from today's mistakes (affects tomorrow's ranges) -------------
        for group, score in scores:
            calibrators[group].record(score, issued=multipliers[group])  # judged against the issued range
        for group, gap, error in trust_pairs:
            trust.record(group, gap, error)

    return BacktestResult(pd.DataFrame(trade_rows), pd.DataFrame(truth_rows), calibrators, trust, days[-1])
