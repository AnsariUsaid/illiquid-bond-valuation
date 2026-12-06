"""Turn an engine RunResult into the JSON each UI page needs.

Plain functions, no web code: easy to test and easy to read. Every number the UI shows
comes from here, so the UI itself never does any maths.
"""

import math

import numpy as np
import pandas as pd

from illiquid.bonds import clean_prices_from_zspreads
from illiquid.data.loader import bonds_by_id
from illiquid.data.schema import RATING_SCALE
from illiquid.evaluation.metrics import STALENESS_BUCKETS
from illiquid.uncertainty import LEVELS
from illiquid.uncertainty.intervals import level_name

ROLLING_WEEKS = 8
FREQUENCY_NAMES = {1: "Annual", 2: "Semi-annual", 4: "Quarterly", 12: "Monthly"}


def num(value, digits: int = 2):
    """A JSON-safe rounded number (missing values become null)."""
    if value is None:
        return None
    value = float(value)
    return None if math.isnan(value) else round(value, digits)


def day(value) -> str:
    return str(pd.Timestamp(value).date())


def _mae(guess: pd.Series, actual: pd.Series) -> float | None:
    return num((guess - actual).abs().mean(), 3) if len(guess) else None


def _rating_order(ratings) -> list[str]:
    return sorted(set(ratings), key=RATING_SCALE.index)


# ---------------------------------------------------------------------------
# Shared: every replayed trade with its 90% range in rupees
# ---------------------------------------------------------------------------

def trade_history(result) -> pd.DataFrame:
    """The backtest's trade log plus the 90% range turned into prices.

    The range is built in spread terms; a higher spread means a lower price, so the top of
    the spread range gives the bottom of the price range.
    """
    log = result.backtest.trade_log
    bonds = bonds_by_id(result.market.bonds)
    lows, highs = [], []
    for row in log.itertuples():
        settle = row.date.date()
        spreads = np.array([row.guess_spread_bps + row.half_width_bps_90,
                            row.guess_spread_bps - row.half_width_bps_90]) / 10_000
        low, high = clean_prices_from_zspreads(bonds[row.bond_id], settle, result.curves.curve_on(settle), spreads)
        lows.append(low)
        highs.append(high)
    return log.assign(low_90=lows, high_90=highs)


# ---------------------------------------------------------------------------
# Page 1: Overview
# ---------------------------------------------------------------------------

def overview(result, dataset: str) -> dict:
    v = result.valuations
    run = result.metrics["run"]
    ranges = result.metrics["vs_trades"]["ranges"]
    log = result.backtest.trade_log
    with_previous = log.dropna(subset=["last_price"])  # fair comparison: every method has a guess
    terms = result.market.bonds.set_index("bond_id")
    value_date = pd.Timestamp(run["value_date"])

    rows = []
    for r in v.itertuples():
        b = terms.loc[r.bond_id]
        rows.append({
            "id": r.bond_id, "issuer": r.issuer_id, "rating": r.rating, "sector": r.sector,
            "price": num(r.price, 3), "low_90": num(r.price_low_90, 3), "high_90": num(r.price_high_90, 3),
            "days": None if pd.isna(r.days_since_trade) else int(r.days_since_trade),
            "coupon": num(b["coupon_rate"] * 100, 3),
            "years_left": num((b["maturity_date"] - value_date).days / 365, 2),
        })

    return {
        "dataset": dataset,
        "value_date": run["value_date"],
        "bonds_valued": run["bonds_valued"],
        "bonds_in_file": int(len(result.market.bonds)),
        "trades_used": run["trades_used"],
        "sectors": sorted(v["sector"].unique()),
        "ratings": _rating_order(v["rating"]),
        "accuracy": {
            "n": int(len(with_previous)),
            "model": _mae(with_previous["guess_price"], with_previous["actual_price"]),
            "last_price": _mae(with_previous["last_price"], with_previous["actual_price"]),
            "peer": _mae(with_previous["peer_price"], with_previous["actual_price"]),
        },
        "coverage_90": {"promised": 0.90, "actual": ranges["coverage"]["90"], "n": ranges["n"]},
        "problems": {
            "count": len(result.market.problems),
            "rows": [{"file": p.file, "line": p.line, "reason": p.reason} for p in result.market.problems[:50]],
        },
        "bonds": rows,
    }


# ---------------------------------------------------------------------------
# Page 2: Bond Explorer
# ---------------------------------------------------------------------------

def bond_detail(result, bond_id: str, history: pd.DataFrame) -> dict:
    """Everything about one bond. Raises KeyError if the bond was not valued."""
    v = result.valuations.set_index("bond_id")
    if bond_id not in v.index:
        raise KeyError(bond_id)
    r = v.loc[bond_id]
    b = result.market.bonds.set_index("bond_id").loc[bond_id]
    value_date = pd.Timestamp(result.metrics["run"]["value_date"])
    bond = bonds_by_id(result.market.bonds.loc[result.market.bonds["bond_id"] == bond_id])[bond_id]
    curve = result.curves.curve_on(value_date.date())

    # How the price was built, step by step, each step repriced in rupees.
    model_bps = r["model_bps"]
    with_company_bps = model_bps + r["company_bps"]
    has_trade = not pd.isna(r["own_gap_bps"])
    last_trade_view_bps = with_company_bps + (r["own_gap_bps"] if has_trade else 0.0)
    prices = clean_prices_from_zspreads(
        bond, value_date.date(), curve,
        np.array([model_bps, with_company_bps, last_trade_view_bps, r["spread_bps"]]) / 10_000,
    )
    trades = result.spread_trades[result.spread_trades["bond_id"] == bond_id].sort_values("trade_date")
    last = trades.iloc[-1] if len(trades) else None

    past = history[history["bond_id"] == bond_id].sort_values("date")
    similar = (
        result.valuations[(result.valuations["rating"] == r["rating"]) & (result.valuations["bond_id"] != bond_id)]
        .assign(gap=lambda t: (t["spread_bps"] - r["spread_bps"]).abs())
        .nsmallest(5, "gap")
    )

    return {
        "id": bond_id,
        "issuer": b["issuer_id"],
        "value_date": day(value_date),
        "terms": {
            "rating": b["rating"], "sector": b["sector"], "seniority": b["seniority"].replace("_", " "),
            "coupon": num(b["coupon_rate"] * 100, 3), "frequency": FREQUENCY_NAMES[int(b["frequency"])],
            "day_count": b["day_count"], "issue_date": day(b["issue_date"]),
            "maturity_date": day(b["maturity_date"]), "issue_size": num(b["issue_size"], 1),
            "years_left": num((b["maturity_date"] - value_date).days / 365, 2),
        },
        "price": num(r["price"], 3),
        "spread_bps": num(r["spread_bps"], 1),
        "calibrated": bool(r["calibrated"]),
        "levels": [
            {"level": name, "low": num(r[f"price_low_{name}"], 3), "high": num(r[f"price_high_{name}"], 3)}
            for name in (level_name(level) for level in LEVELS)
        ],
        "build": {
            "model_price": num(prices[0], 3), "model_bps": num(model_bps, 1),
            "company_bps": num(r["company_bps"], 1), "with_company_price": num(prices[1], 3),
            "has_trade": has_trade,
            "last_trade_price": num(last["clean_price"], 3) if last is not None else None,
            "last_trade_date": day(last["trade_date"]) if last is not None else None,
            "days_since_trade": None if pd.isna(r["days_since_trade"]) else int(r["days_since_trade"]),
            "own_gap_bps": num(r["own_gap_bps"], 1) if has_trade else None,
            "last_trade_view_price": num(prices[2], 3),
            "trust": num(r["trust"], 3),
            "final_price": num(prices[3], 3),
            "final_bps": num(r["spread_bps"], 1),
        },
        "history": [
            {"date": day(h.date), "guess": num(h.guess_price, 3), "low": num(h.low_90, 3), "high": num(h.high_90, 3),
             "actual": num(h.actual_price, 3), "inside": bool(h.inside_90), "calibrated": bool(h.calibrated)}
            for h in past.itertuples()
        ],
        "similar": [
            {"id": s.bond_id, "issuer": s.issuer_id, "sector": s.sector, "price": num(s.price, 3),
             "low_90": num(s.price_low_90, 3), "high_90": num(s.price_high_90, 3), "spread_bps": num(s.spread_bps, 1)}
            for s in similar.itertuples()
        ],
    }


# ---------------------------------------------------------------------------
# Page 3: Range Honesty
# ---------------------------------------------------------------------------

def _rolling_coverage(calibrated: pd.DataFrame) -> list[dict]:
    """Share of trades inside the 90% range over the last 8 weeks, week by week."""
    weekly = calibrated.set_index("date")["inside_90"].astype(float).resample("W-FRI").agg(["sum", "count"])
    hits = weekly["sum"].rolling(ROLLING_WEEKS, min_periods=ROLLING_WEEKS).sum()
    count = weekly["count"].rolling(ROLLING_WEEKS, min_periods=ROLLING_WEEKS).sum()
    share = (hits / count).dropna()
    return [{"week": day(w), "coverage": num(c, 4)} for w, c in share.items()]


def honesty(result, dataset: str) -> dict:
    m = result.metrics
    ranges = m["vs_trades"]["ranges"]
    log = result.backtest.trade_log
    calibrated = log[log["calibrated"]]
    with_previous = log.dropna(subset=["last_price"])  # the log already carries each bond's rating

    by_rating = []
    for rating in _rating_order(with_previous["rating"]) + ["ALL"]:
        part = with_previous if rating == "ALL" else with_previous[with_previous["rating"] == rating]
        by_rating.append({
            "rating": rating, "n": int(len(part)),
            "model": _mae(part["guess_price"], part["actual_price"]),
            "last_price": _mae(part["last_price"], part["actual_price"]),
            "peer": _mae(part["peer_price"], part["actual_price"]),
            "coverage_90": num(calibrated["inside_90"].mean() if rating == "ALL"
                               else calibrated.loc[calibrated["rating"] == rating, "inside_90"].mean(), 4),
        })

    days = calibrated["days_since_trade"].fillna(10**5)
    staleness = []
    for low, high, name in STALENESS_BUCKETS:
        part = calibrated[(days > low) & (days <= high)]
        if len(part):
            staleness.append({
                "bucket": name, "n": int(len(part)),
                "coverage_90": num(part["inside_90"].mean(), 4),
                "width_bps": num(2 * part["half_width_bps_90"].mean(), 1),
            })

    rolling = _rolling_coverage(calibrated)
    values = [w["coverage"] for w in rolling]
    truth = m.get("vs_truth")

    return {
        "dataset": dataset,
        "n": ranges["n"],
        "levels": [
            {"level": name, "promised": int(name) / 100, "actual": ranges["coverage"][name],
             "width_bps": ranges["mean_width_bps"][name]}
            for name in ranges["coverage"]
        ],
        "by_rating": by_rating,
        "rolling": rolling,
        "rolling_weeks": ROLLING_WEEKS,
        "rolling_summary": {
            "min": num(min(values), 4) if values else None,
            "max": num(max(values), 4) if values else None,
            "share_within_3pts": num(np.mean([abs(x - 0.90) <= 0.03 for x in values]), 3) if values else None,
        },
        "staleness": staleness,
        "truth": None if truth is None else [
            {"level": name, "trades": ranges["coverage"][name], "truth": truth["coverage"][name]}
            for name in ranges["coverage"]
        ],
    }
