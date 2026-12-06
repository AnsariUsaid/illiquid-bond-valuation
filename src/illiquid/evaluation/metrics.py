"""The scorecard: how accurate are the guesses, and are the ranges honest?

accuracy  mean absolute error (MAE): the average size of a miss, in basis points
          (spread) and rupees per 100 face (price). Lower is better.
coverage  the share of actual values that landed inside the range. A 90% range
          should cover about 90%. Too low = overconfident, too high = too cautious.
width     average full width of the range (bps). Narrower is better, but only if
          coverage holds.
"""

import math

import pandas as pd

from illiquid.data.schema import RATING_SCALE
from illiquid.uncertainty import LEVELS
from illiquid.uncertainty.groups import GROUPS
from illiquid.uncertainty.intervals import level_name

# (lower, upper, name): built from the calibration groups so the two can never disagree.
STALENESS_BUCKETS = [
    (GROUPS[i - 1][1] if i else -1, upper if upper != float("inf") else 10**6, name)
    for i, (name, upper) in enumerate(GROUPS)
]


def _round(value, digits: int):
    """Round a number for the scorecard. "No data" (NaN, e.g. the mean of zero trades) becomes None.

    None is written as `null` in JSON. A bare NaN is not valid JSON, so strict readers
    (jq, browsers, the web API) would reject the whole file.
    """
    value = float(value)
    return None if math.isnan(value) else round(value, digits)


def _mae(guess: pd.Series, actual: pd.Series, digits: int):
    """Mean absolute error: the average size of a miss."""
    return _round((guess - actual).abs().mean(), digits)


def _coverage_table(log: pd.DataFrame, levels) -> dict:
    return {level_name(level): _round(log[f"inside_{level_name(level)}"].mean(), 4) for level in levels}


def _staleness_coverage(log: pd.DataFrame) -> dict:
    """90% coverage split by how long ago the bond last traded (never traded counts as over 90)."""
    days = log["days_since_trade"].fillna(10**5)
    out = {}
    for low, high, name in STALENESS_BUCKETS:
        part = log[(days > low) & (days <= high)]
        if len(part):
            out[name] = {"n": int(len(part)), "coverage_90": _round(part["inside_90"].mean(), 4)}
    return out


def _rating_coverage(log: pd.DataFrame) -> dict:
    """90% coverage split by rating: an average can hide a whole rating band being short."""
    if "rating" not in log.columns:
        return {}
    order = {r: i for i, r in enumerate(RATING_SCALE)}
    out = {}
    for rating, part in sorted(log.groupby("rating"), key=lambda item: order.get(item[0], 99)):
        out[rating] = {"n": int(len(part)), "coverage_90": _round(part["inside_90"].mean(), 4)}
    return out


def trade_metrics(trade_log: pd.DataFrame, levels=LEVELS) -> dict:
    """Scorecard against the next trades (the real-life test). Only calibrated days count for ranges."""
    log = trade_log
    with_last = log.dropna(subset=["last_price"])  # last-price baseline needs a previous trade
    accuracy = {
        "all_trades": {
            "n": int(len(log)),
            "model_mae_bps": _mae(log["guess_spread_bps"], log["actual_spread_bps"], 2),
            "peer_mae_bps": _mae(log["peer_spread_bps"], log["actual_spread_bps"], 2),
            "model_mae_price": _mae(log["guess_price"], log["actual_price"], 4),
            "peer_mae_price": _mae(log["peer_price"], log["actual_price"], 4),
        },
        "trades_with_a_previous_trade": {
            "n": int(len(with_last)),
            "model_mae_price": _mae(with_last["guess_price"], with_last["actual_price"], 4),
            "last_price_mae_price": _mae(with_last["last_price"], with_last["actual_price"], 4),
        },
    }
    calibrated = log[log["calibrated"]]
    ranges = {
        "n": int(len(calibrated)),
        "coverage": _coverage_table(calibrated, levels),
        "mean_width_bps": {level_name(level): _round(2 * calibrated[f"half_width_bps_{level_name(level)}"].mean(), 2)
                           for level in levels},
        "coverage_90_by_staleness": _staleness_coverage(calibrated),
        "coverage_90_by_rating": _rating_coverage(calibrated),
    }
    return {"accuracy": accuracy, "ranges": ranges}


def truth_metrics(truth_log: pd.DataFrame, levels=LEVELS) -> dict:
    """Scorecard against the hidden true spreads (practice data only)."""
    if truth_log.empty:
        return {}
    calibrated = truth_log[truth_log["calibrated"]]
    return {
        "n": int(len(truth_log)),
        "model_mae_bps": _mae(truth_log["guess_spread_bps"], truth_log["true_spread_bps"], 2),
        "peer_mae_bps": _mae(truth_log["peer_spread_bps"], truth_log["true_spread_bps"], 2),
        "coverage": _coverage_table(calibrated, levels),
    }


def _show(value, fmt: str, scale: float = 1.0, suffix: str = "") -> str:
    """Format a scorecard number, or "n/a" when there was no data for it."""
    return "n/a" if value is None else format(value * scale, fmt) + suffix


def summary_text(metrics: dict) -> str:
    """A short, readable scorecard for the terminal."""
    t = metrics["vs_trades"]
    a, b = t["accuracy"]["all_trades"], t["accuracy"]["trades_with_a_previous_trade"]
    r = t["ranges"]
    lines = [
        "SCORECARD vs next trades (what you can check in real life)",
        f"  Accuracy on {a['n']} trades       model    peer-average baseline",
        f"    avg spread miss (bps)       {_show(a['model_mae_bps'], '>6.2f')}   {_show(a['peer_mae_bps'], '>6.2f')}",
        f"    avg price miss (Rs/100)     {_show(a['model_mae_price'], '>6.3f')}   {_show(a['peer_mae_price'], '>6.3f')}",
        (f"  On {b['n']} trades with a previous trade: model {_show(b['model_mae_price'], '.3f')}"
         f" vs last-price baseline {_show(b['last_price_mae_price'], '.3f')} (Rs/100)"),
        f"  Range honesty on {r['n']} trades     promised  actual   avg width (bps)",
    ]
    for name, actual in r["coverage"].items():
        width = r["mean_width_bps"][name]
        lines.append(f"    {name}% range                        {name:>3}%   {_show(actual, '>5.1f', 100, '%'):>6}"
                     f"   {_show(width, '>7.1f')}")
    if r["n"] == 0:
        lines.append("    (no range is calibrated yet: too little history, so ranges are flagged as uncalibrated)")
    if metrics.get("vs_truth"):
        v = metrics["vs_truth"]
        cov = ", ".join(f"{k}%->{_show(x, '.1f', 100, '%')}" for k, x in v["coverage"].items())
        lines += [
            "SCORECARD vs hidden true spreads (practice data only)",
            (f"  avg spread miss: model {_show(v['model_mae_bps'], '.2f')} bps"
             f" vs peer baseline {_show(v['peer_mae_bps'], '.2f')} bps"),
            f"  true value inside range: {cov}",
        ]
    return "\n".join(lines)


def build_metrics(trade_log: pd.DataFrame, truth_log: pd.DataFrame, levels=LEVELS) -> dict:
    metrics = {"vs_trades": trade_metrics(trade_log, levels)}
    tm = truth_metrics(truth_log, levels)
    if tm:
        metrics["vs_truth"] = tm
    return metrics

