"""Turn spread guesses into price guesses with calibrated price ranges.

For each level (50/80/90/95%), with q from the calibrator:

    spread range = spread guess +/- q x trade_sd
    price range  = the two ends of the spread range, repriced with the bond maths

A higher spread means a lower price, so the TOP of the spread range gives the
BOTTOM of the price range. Price falls steadily as spread rises, so repricing the
two ends is exact (no approximation).
"""

import numpy as np
import pandas as pd

from illiquid.bonds import clean_prices_from_zspreads
from illiquid.bonds.pricing import ZeroCurve
from illiquid.data.loader import bonds_by_id


def level_name(level: float) -> str:
    """0.9 -> '90' (used in column names like price_low_90)."""
    return f"{round(level * 100)}"


def mistake_score(observed_spread_bps, predicted_spread_bps, trade_sd_bps) -> np.ndarray:
    """|actual - guess| / unsureness: what the calibrator learns from."""
    return np.abs(np.asarray(observed_spread_bps) - np.asarray(predicted_spread_bps)) / np.asarray(trade_sd_bps)


def add_price_ranges(
    table: pd.DataFrame,
    bonds: pd.DataFrame,
    value_date: pd.Timestamp,
    curve: ZeroCurve,
    multipliers: dict[float, float],
    calibrated: bool,
) -> pd.DataFrame:
    """Add price, and spread/price ranges for every level, to the estimator's table."""
    bond_objects = bonds_by_id(bonds[bonds["bond_id"].isin(table["bond_id"])])
    levels = sorted(multipliers)
    day = value_date.date()

    out = table.copy()
    for level in levels:
        name = level_name(level)
        out[f"spread_low_{name}"] = out["spread_bps"] - multipliers[level] * out["trade_sd_bps"]
        out[f"spread_high_{name}"] = out["spread_bps"] + multipliers[level] * out["trade_sd_bps"]

    # Price the guess and every range end in one call per bond.
    spread_columns = ["spread_bps"] + [f"spread_{side}_{level_name(level)}" for level in levels for side in ("low", "high")]
    prices = []
    for row in out[["bond_id"] + spread_columns].itertuples(index=False):
        spreads_decimal = np.array(row[1:], dtype=float) / 10_000
        prices.append(clean_prices_from_zspreads(bond_objects[row[0]], day, curve, spreads_decimal))
    prices = np.array(prices)

    out["price"] = prices[:, 0]
    for i, level in enumerate(levels):
        name = level_name(level)
        out[f"price_high_{name}"] = prices[:, 1 + 2 * i]  # low spread  -> high price
        out[f"price_low_{name}"] = prices[:, 2 + 2 * i]   # high spread -> low price
    out["calibrated"] = calibrated
    out.insert(1, "value_date", value_date)
    return out
