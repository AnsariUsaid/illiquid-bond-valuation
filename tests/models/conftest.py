"""Shared test data for the model tests: one small practice market, built once."""

import pytest

from illiquid.curves import fit_curve_history
from illiquid.data.simulator import SimulationConfig, simulate_market
from illiquid.models.spreads import add_trade_spreads


@pytest.fixture(scope="session")
def small_market():
    market = simulate_market(SimulationConfig(seed=11, n_issuers=40, n_bonds=150, n_days=160))
    curves = fit_curve_history(market.curve_points)
    spread_trades, skipped = add_trade_spreads(market.trades, market.bonds, curves)
    return market, curves, spread_trades, skipped
