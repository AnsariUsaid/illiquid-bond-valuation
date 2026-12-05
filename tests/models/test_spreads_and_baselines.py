"""Trade spreads and the two baselines."""

import numpy as np
import pandas as pd
import pytest

from illiquid.models.baselines import last_price, peer_average_spread


def test_every_valid_trade_gets_a_spread(small_market):
    market, _, spread_trades, skipped = small_market
    assert skipped == 0
    assert len(spread_trades) == len(market.trades)
    assert spread_trades["spread_bps"].notna().all()
    assert {"rating", "sector", "maturity_date"} <= set(spread_trades.columns)


def test_trade_spreads_match_the_hidden_truth(small_market):
    # Trade prices are truth + noise, so implied spreads should sit close to the true spread.
    market, _, spread_trades, _ = small_market
    both = spread_trades.merge(market.truth, left_on=["trade_date", "bond_id"], right_on=["date", "bond_id"])
    gap = (both["spread_bps"] - both["true_spread_bps"]).abs()
    assert gap.median() < 15  # bps; the trade noise is typically 6-25 bps


def test_last_price_uses_only_earlier_trades(small_market):
    _, _, spread_trades, _ = small_market
    bond = spread_trades["bond_id"].value_counts().index[0]
    trades = spread_trades[spread_trades["bond_id"] == bond].sort_values("trade_date")
    second_date = trades["trade_date"].iloc[1]
    result = last_price(spread_trades, second_date)
    assert result[bond] == trades["clean_price"].iloc[0]  # the trade ON second_date is not visible


def test_last_price_missing_for_never_traded_bond(small_market):
    market, _, spread_trades, _ = small_market
    result = last_price(spread_trades, spread_trades["trade_date"].max() + pd.Timedelta(days=1))
    never_traded = set(market.bonds["bond_id"]) - set(spread_trades["bond_id"])
    assert never_traded.isdisjoint(result.index)


def test_peer_average_covers_every_bond_and_orders_by_rating(small_market):
    market, _, spread_trades, _ = small_market
    value_date = spread_trades["trade_date"].max()
    peer = peer_average_spread(spread_trades, market.bonds, value_date)
    assert set(peer.index) == set(market.bonds["bond_id"])  # even never-traded bonds get a value
    assert np.isfinite(peer).all()
    by_rating = peer.groupby(market.bonds.set_index("bond_id")["rating"]).mean()
    assert by_rating.get("AAA", 0) < by_rating.get("BBB", np.inf)


def test_peer_average_ignores_future_trades(small_market):
    market, _, spread_trades, _ = small_market
    value_date = spread_trades["trade_date"].iloc[len(spread_trades) // 2]
    before = peer_average_spread(spread_trades, market.bonds, value_date)
    future_junk = spread_trades[spread_trades["trade_date"] >= value_date].assign(spread_bps=99_999.0)
    with_junk = pd.concat([spread_trades[spread_trades["trade_date"] < value_date], future_junk])
    pd.testing.assert_series_equal(before, peer_average_spread(with_junk, market.bonds, value_date))


def test_peer_average_with_no_recent_trades_raises(small_market):
    market, _, spread_trades, _ = small_market
    with pytest.raises(ValueError):
        peer_average_spread(spread_trades, market.bonds, spread_trades["trade_date"].min())
