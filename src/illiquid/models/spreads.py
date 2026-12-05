"""Turn trade prices into credit spreads.

Prices cannot be compared across bonds (a 7% coupon bond and a 9% coupon bond
have very different prices even if equally risky). Spreads can. So every trade
price is converted into the Z-spread it implies, using the government curve of
that day and the bond maths from illiquid.bonds.
"""

import pandas as pd

from illiquid.bonds import accrued_interest, zspread_from_dirty_price
from illiquid.curves import CurveHistory
from illiquid.data.loader import bonds_by_id


def add_trade_spreads(trades: pd.DataFrame, bonds: pd.DataFrame, curves: CurveHistory) -> tuple[pd.DataFrame, int]:
    """Return the trades with the bond's details and a `spread_bps` column added.

    Also returns how many trades were skipped (no curve on or before the trade
    date, or a price no spread can explain). Skipped trades are not used.
    """
    bond_objects = bonds_by_id(bonds)
    spreads = []
    for row in trades.itertuples():
        day = row.trade_date.date()
        try:
            curve = curves.curve_on(day)
            bond = bond_objects[row.bond_id]
            dirty = row.clean_price + accrued_interest(bond, day)
            spreads.append(zspread_from_dirty_price(bond, day, curve, dirty) * 10_000)
        except ValueError:
            spreads.append(float("nan"))

    out = trades.copy()
    out["spread_bps"] = spreads
    skipped = int(out["spread_bps"].isna().sum())
    out = out.dropna(subset=["spread_bps"])
    out = out.merge(bonds, on="bond_id", how="left")  # attach rating, sector, ... for the model
    return out.reset_index(drop=True), skipped
