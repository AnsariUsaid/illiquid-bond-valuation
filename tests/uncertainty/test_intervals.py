"""Price ranges: correct direction, nested levels, and honest coverage on a practice market."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from illiquid.bonds import (
    Bond,
    accrued_interest,
    clean_prices_from_zspreads,
    dirty_price_from_zspread,
)
from illiquid.models.estimator import estimate_spreads, fit_estimator
from illiquid.uncertainty import AdaptiveConformalCalibrator
from illiquid.uncertainty.intervals import add_price_ranges, mistake_score

LEVELS = (0.50, 0.80, 0.90, 0.95)


def test_batch_pricing_matches_one_by_one():
    bond = Bond(date(2022, 1, 10), date(2031, 1, 10), coupon_rate=0.09, frequency=2)
    curve = lambda t: 0.065 + 0.002 * t  # noqa: E731
    spreads = [0.005, 0.015, 0.03]
    batch = clean_prices_from_zspreads(bond, date(2025, 5, 5), curve, spreads)
    one_by_one = [dirty_price_from_zspread(bond, date(2025, 5, 5), curve, s) - accrued_interest(bond, date(2025, 5, 5))
                  for s in spreads]
    np.testing.assert_allclose(batch, one_by_one, rtol=1e-12)


def test_mistake_score():
    np.testing.assert_allclose(mistake_score([130, 70], [100, 100], [15, 30]), [2.0, 1.0])


@pytest.fixture(scope="module")
def ranged_table(small_market):
    market, curves, spread_trades, _ = small_market
    value_date = pd.Timestamp(sorted(market.truth["date"].unique())[-3])
    table = estimate_spreads(fit_estimator(spread_trades, value_date), market.bonds, value_date, spread_trades)
    multipliers = {0.50: 0.7, 0.80: 1.3, 0.90: 1.7, 0.95: 2.0}
    return add_price_ranges(table, market.bonds, value_date, curves.curve_on(value_date.date()), multipliers, True)


def test_price_sits_inside_its_ranges_and_ranges_are_nested(ranged_table):
    t = ranged_table
    assert (t["price_low_50"] < t["price"]).all() and (t["price"] < t["price_high_50"]).all()
    for narrow, wide in [("50", "80"), ("80", "90"), ("90", "95")]:
        assert (t[f"price_low_{wide}"] < t[f"price_low_{narrow}"]).all()
        assert (t[f"price_high_{narrow}"] < t[f"price_high_{wide}"]).all()
    assert (t["price_low_95"] > 0).all()
    assert t["calibrated"].all()


def test_stale_bonds_get_wider_price_ranges_in_spread_terms(ranged_table):
    t = ranged_table
    width = t["spread_high_90"] - t["spread_low_90"]
    fresh = width[t["days_since_trade"] <= 5].mean()
    stale = width[(t["days_since_trade"] > 60) | t["days_since_trade"].isna()].mean()
    assert fresh < stale


def test_walk_forward_coverage_of_next_trades_is_honest(small_market):
    # Mini replay: each week, guess spreads, then score the trades that happen that week.
    market, curves, spread_trades, _ = small_market
    calibrator = AdaptiveConformalCalibrator(levels=LEVELS)
    days = sorted(spread_trades["trade_date"].unique())
    hits, total = 0, 0
    for start in days[40::5]:
        start = pd.Timestamp(start)
        table = estimate_spreads(fit_estimator(spread_trades, start), market.bonds, start, spread_trades)
        week = spread_trades[(spread_trades["trade_date"] >= start)
                             & (spread_trades["trade_date"] < start + pd.Timedelta(days=7))]
        merged = week.merge(table[["bond_id", "spread_bps", "trade_sd_bps"]], on="bond_id",
                            suffixes=("_actual", "_guess"))
        q = calibrator.multiplier(0.90)
        scores = mistake_score(merged["spread_bps_actual"], merged["spread_bps_guess"], merged["trade_sd_bps"])
        if calibrator.is_calibrated:
            hits += int((scores <= q).sum())
            total += len(scores)
        for s in scores:
            calibrator.record(float(s))
    assert total > 200
    assert hits / total == pytest.approx(0.90, abs=0.06)
