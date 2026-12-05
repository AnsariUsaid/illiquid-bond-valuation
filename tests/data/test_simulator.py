"""Practice-market generator: repeatable, valid, sparse and realistic."""

import numpy as np
import pandas as pd
import pytest

from illiquid.curves import fit_curve_history
from illiquid.data import load_market
from illiquid.data.simulator import (
    RATING_LEVEL_BPS,
    SimulationConfig,
    simulate_market,
    write_market,
)

SMALL = SimulationConfig(seed=7, n_issuers=25, n_bonds=80, n_days=80)


@pytest.fixture(scope="module")
def market():
    return simulate_market(SMALL)


def test_same_seed_gives_identical_market(market):
    again = simulate_market(SMALL)
    pd.testing.assert_frame_equal(market.trades, again.trades)
    pd.testing.assert_frame_equal(market.truth, again.truth)


def test_different_seed_gives_different_market(market):
    other = simulate_market(SimulationConfig(seed=8, n_issuers=25, n_bonds=80, n_days=80))
    assert not market.trades.equals(other.trades)


def test_output_passes_our_own_checker_with_no_problems(market, tmp_path):
    write_market(market, tmp_path)
    loaded = load_market(tmp_path)
    assert loaded.problems == []
    assert len(loaded.bonds) == SMALL.n_bonds
    assert len(loaded.trades) == len(market.trades)


def test_answer_key_is_a_separate_file(market, tmp_path):
    write_market(market, tmp_path)
    assert (tmp_path / "truth.csv").exists()
    assert "true_clean_price" not in pd.read_csv(tmp_path / "trades.csv").columns


def test_trading_is_sparse(market):
    trades_per_bond = market.trades.groupby("bond_id").size().reindex(market.bonds["bond_id"], fill_value=0)
    # Over 80 business days a typical bond trades only a few times.
    assert trades_per_bond.median() <= 10


def test_trades_happen_only_while_bond_is_alive(market):
    t = market.trades.merge(market.bonds[["bond_id", "issue_date", "maturity_date"]], on="bond_id")
    assert (t["trade_date"] >= t["issue_date"]).all()
    assert (t["trade_date"] < t["maturity_date"]).all()


def test_riskier_ratings_have_higher_true_spreads():
    big = simulate_market(SimulationConfig(seed=1, n_issuers=200, n_bonds=300, n_days=20))
    avg = big.truth.merge(big.bonds[["bond_id", "rating"]]).groupby("rating")["true_spread_bps"].mean()
    order = [r for r in RATING_LEVEL_BPS if r in avg.index]
    assert list(avg[order]) == sorted(avg[order])


def test_trade_prices_are_near_the_true_price(market):
    # Match trades to answer-key rows on the same day, then compare prices.
    both = market.trades.merge(market.truth, left_on=["trade_date", "bond_id"], right_on=["date", "bond_id"])
    assert len(both) > 0
    gap = (both["clean_price"] - both["true_clean_price"]).abs()
    assert gap.median() < 1.0  # typically well under 1 rupee per 100


def test_published_curve_fits_cleanly(market):
    history = fit_curve_history(market.curve_points)
    assert len(history.dates) == SMALL.n_days
    first = history.curve_on(history.dates[0])
    assert first.fit_rmse < 0.0001  # under 1 bp


def test_shock_raises_spreads_after_shock_day():
    calm = simulate_market(SimulationConfig(seed=3, n_issuers=20, n_bonds=40, n_days=40))
    shocked = simulate_market(SimulationConfig(seed=3, n_issuers=20, n_bonds=40, n_days=40, shock_day=20, shock_bps=150))
    diff = shocked.truth["true_spread_bps"] - calm.truth["true_spread_bps"]
    before = calm.truth["date"] < pd.bdate_range(SMALL.start, periods=40)[20]
    assert np.allclose(diff[before], 0)
    assert (diff[~before] > 0).all()
