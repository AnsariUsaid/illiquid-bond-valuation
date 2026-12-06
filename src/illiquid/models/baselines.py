"""Two simple methods the real model has to beat.

If the model cannot beat these, it is not adding value. Both only look at trades
strictly BEFORE the valuation date.

  last price      the bond's most recent traded clean price, used as-is
  peer average    the recent average spread of similar bonds (same rating and
                  a similar remaining maturity), turned back into a price later
"""

import numpy as np
import pandas as pd

from illiquid.data.loader import DataError

# Remaining-maturity buckets (years) used to decide which bonds are "similar".
MATURITY_BUCKETS = [0, 3, 7, np.inf]
PEER_WINDOW_DAYS = 90


def last_price(spread_trades: pd.DataFrame, value_date: pd.Timestamp) -> pd.Series:
    """Most recent clean price per bond, using trades before `value_date`. Indexed by bond_id."""
    past = spread_trades[spread_trades["trade_date"] < value_date]
    return past.sort_values("trade_date", kind="stable").groupby("bond_id")["clean_price"].last()


def _maturity_bucket(years_left: pd.Series) -> pd.Series:
    return pd.cut(years_left, MATURITY_BUCKETS, labels=False, right=False)


def peer_average_spread(spread_trades: pd.DataFrame, bonds: pd.DataFrame, value_date: pd.Timestamp) -> pd.Series:
    """Average recent spread of similar bonds, for every bond. Indexed by bond_id.

    "Similar" = same rating and same maturity bucket. If there are no such trades,
    fall back to the same rating, and finally to all recent trades.
    """
    recent = spread_trades[
        (spread_trades["trade_date"] < value_date)
        & (spread_trades["trade_date"] >= value_date - pd.Timedelta(days=PEER_WINDOW_DAYS))
    ].copy()
    if recent.empty:
        raise DataError(f"no trades in the {PEER_WINDOW_DAYS} days before {value_date.date()}")

    recent["bucket"] = _maturity_bucket((recent["maturity_date"] - recent["trade_date"]).dt.days / 365)
    by_rating_bucket = recent.groupby(["rating", "bucket"])["spread_bps"].mean()
    by_rating = recent.groupby("rating")["spread_bps"].mean()
    overall = recent["spread_bps"].mean()

    targets = bonds[["bond_id", "rating"]].copy()
    targets["bucket"] = _maturity_bucket((bonds["maturity_date"] - value_date).dt.days / 365)

    result = {}
    for row in targets.itertuples():
        if (row.rating, row.bucket) in by_rating_bucket.index:
            result[row.bond_id] = by_rating_bucket[(row.rating, row.bucket)]
        elif row.rating in by_rating.index:
            result[row.bond_id] = by_rating[row.rating]
        else:
            result[row.bond_id] = overall
    return pd.Series(result, name="spread_bps")
