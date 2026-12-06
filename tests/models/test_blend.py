"""Blending with the last trade: the maths, learning trust, and the full estimator."""

import numpy as np
import pandas as pd
import pytest

from illiquid.models.blend import (
    DEFAULT_TRUST,
    TrustLearner,
    TrustParams,
    blend,
    estimate_trust,
)
from illiquid.models.estimator import estimate_spreads, fit_estimator

PARAMS = TrustParams(noise_var=100.0, drift_var_per_day=4.0)

# --- The blending maths ------------------------------------------------------


def test_no_trade_keeps_model_guess():
    guess, var, trust = blend([200.0], 400.0, [np.nan], [np.nan], PARAMS)
    assert guess[0] == 200.0 and var[0] == 400.0 and trust[0] == 0.0


def test_trade_today_gets_trust_from_noise_only():
    guess, var, trust = blend([200.0], 400.0, [50.0], [0], PARAMS)
    assert trust[0] == pytest.approx(400 / (400 + 100))
    assert guess[0] == pytest.approx(200 + 0.8 * 50)
    assert var[0] == pytest.approx(1 / (1 / 400 + 1 / 100))


def test_trust_fades_as_the_trade_gets_older():
    _, _, trust = blend([200.0] * 4, 400.0, [50.0] * 4, [0, 10, 60, 365], PARAMS)
    assert list(trust) == sorted(trust, reverse=True)
    assert trust[-1] < 0.25


def test_blended_variance_is_below_both_inputs():
    _, var, _ = blend([200.0] * 3, 400.0, [10.0] * 3, [0, 30, 300], PARAMS)
    trade_var = PARAMS.noise_var + PARAMS.drift_var_per_day * np.array([0, 30, 300])
    assert (var < 400.0).all() and (var < trade_var).all() and (var > 0).all()


# --- Learning trust from trade pairs ----------------------------------------------


def test_estimate_trust_recovers_known_noise_and_drift():
    rng = np.random.default_rng(0)
    rows = []
    for b in range(300):
        day, wander = 0, 0.0
        for _ in range(8):
            step = int(rng.integers(1, 60))
            day += step
            wander += rng.normal(0, np.sqrt(4.0 * step))     # drift 4 bps^2 per day
            rows.append((f"B{b}", pd.Timestamp("2024-01-01") + pd.Timedelta(days=day), wander + rng.normal(0, 10)))  # noise 100
    learned = estimate_trust(pd.DataFrame(rows, columns=["bond_id", "trade_date", "own_gap_bps"]))
    assert learned.noise_var == pytest.approx(100, rel=0.35)
    assert learned.drift_var_per_day == pytest.approx(4.0, rel=0.35)


def test_estimate_trust_falls_back_with_too_little_data():
    few = pd.DataFrame({"bond_id": ["B1", "B1"], "trade_date": pd.to_datetime(["2024-01-01", "2024-01-05"]),
                        "own_gap_bps": [1.0, 2.0]})
    assert estimate_trust(few) == DEFAULT_TRUST


# --- The full estimator on a practice market --------------------------------------


def _late_truth_date(market):
    return pd.Timestamp(sorted(market.truth["date"].unique())[-3])


def _errors(market, table, value_date):
    truth = market.truth[market.truth["date"] == value_date].set_index("bond_id")["true_spread_bps"]
    t = table.set_index("bond_id")
    return (t["spread_bps"] - truth).abs(), t


def test_blending_beats_the_model_alone(small_market):
    market, _, spread_trades, _ = small_market
    value_date = _late_truth_date(market)
    table = estimate_spreads(fit_estimator(spread_trades, value_date), market.bonds, value_date, spread_trades)
    blended_error, t = _errors(market, table, value_date)
    model_only_error = ((t["model_bps"] + t["company_bps"]) - blended_error.index.map(
        market.truth[market.truth["date"] == value_date].set_index("bond_id")["true_spread_bps"])).abs()
    assert blended_error.mean() < model_only_error.mean()


def test_uncertainty_is_larger_when_the_last_trade_is_old_or_missing(small_market):
    market, _, spread_trades, _ = small_market
    value_date = _late_truth_date(market)
    table = estimate_spreads(fit_estimator(spread_trades, value_date), market.bonds, value_date, spread_trades)
    fresh = table[table["days_since_trade"] <= 5]["sigma_bps"].mean()
    stale_or_none = table[(table["days_since_trade"] > 60) | table["days_since_trade"].isna()]["sigma_bps"].mean()
    assert fresh < stale_or_none


def test_only_bonds_alive_on_the_date_are_valued(small_market):
    market, _, spread_trades, _ = small_market
    value_date = _late_truth_date(market)
    table = estimate_spreads(fit_estimator(spread_trades, value_date), market.bonds, value_date, spread_trades)
    alive = market.bonds[(market.bonds["issue_date"] <= value_date) & (market.bonds["maturity_date"] > value_date)]
    assert set(table["bond_id"]) == set(alive["bond_id"])
    assert table[["spread_bps", "sigma_bps"]].notna().all().all()


def test_estimator_never_uses_trades_on_or_after_value_date(small_market):
    market, _, spread_trades, _ = small_market
    value_date = _late_truth_date(market)
    clean = estimate_spreads(fit_estimator(spread_trades, value_date), market.bonds, value_date, spread_trades)
    junk = spread_trades[spread_trades["trade_date"] >= value_date].assign(spread_bps=99_999.0)
    poisoned = pd.concat([spread_trades[spread_trades["trade_date"] < value_date], junk])
    dirty = estimate_spreads(fit_estimator(poisoned, value_date), market.bonds, value_date, poisoned)
    pd.testing.assert_frame_equal(clean, dirty)


def test_reused_estimator_still_sees_newer_trades_as_last_trades(small_market):
    market, _, spread_trades, _ = small_market
    value_date = _late_truth_date(market)
    model_date = value_date - pd.Timedelta(days=7)
    table = estimate_spreads(fit_estimator(spread_trades, model_date), market.bonds, value_date, spread_trades)
    traded_this_week = spread_trades[(spread_trades["trade_date"] >= model_date) & (spread_trades["trade_date"] < value_date)]
    if len(traded_this_week):
        bond = traded_this_week["bond_id"].iloc[-1]
        assert table.set_index("bond_id").loc[bond, "days_since_trade"] < 7


# --- Trust learned from our own past guesses ----------------------------------------


def test_trust_learner_finds_the_share_of_the_gap_that_persists():
    rng = np.random.default_rng(0)
    learner = TrustLearner(["fresh", "stale"], min_pairs=50)
    for _ in range(800):
        gap = rng.normal(0, 30)
        learner.record("fresh", gap, 0.3 * gap + rng.normal(0, 10))  # 30% of the gap shows up again
    for _ in range(10):
        learner.record("stale", 5.0, 5.0)
    trust = learner.trust()
    assert trust["fresh"] == pytest.approx(0.3, abs=0.03)
    assert np.isnan(trust["stale"])  # not enough evidence yet: the formula is used


def test_trust_learner_stays_between_zero_and_one():
    learner = TrustLearner(["g"], min_pairs=5)
    for gap in [10.0, -10.0, 20.0, -20.0, 15.0, -15.0]:
        learner.record("g", gap, -2 * gap)  # gaps reverse: best trust would be negative
    assert learner.trust()["g"] == 0.0


def test_learned_trust_replaces_the_formula_and_keeps_variance_consistent():
    guess, var, trust = blend([100.0, 100.0], 100.0, [20.0, 20.0], [5, 5], DEFAULT_TRUST, [0.25, np.nan])
    assert trust[0] == 0.25 and guess[0] == pytest.approx(105.0)
    assert var[0] == pytest.approx(100.0 * 0.75)
    formula_var = 1 / (1 / 100.0 + 1 / (DEFAULT_TRUST.noise_var + DEFAULT_TRUST.drift_var_per_day * 5))
    assert var[1] == pytest.approx(formula_var)  # no learned value: the formula, as before


# --- Fat-finger guard after a market-wide move -----------------------------------------


def test_a_market_wide_move_is_not_mistaken_for_fat_fingers(small_market):
    # Between retrains the model still prices the old market. If every trade since then moved
    # +100 bp together, those trades are real: none may be flagged as a suspect print.
    market, _, spread_trades, _ = small_market
    model_date = pd.Timestamp(sorted(spread_trades["trade_date"].unique())[-20])
    estimator = fit_estimator(spread_trades, model_date)
    value_date = model_date + pd.Timedelta(days=10)
    shocked = spread_trades.copy()
    after = (shocked["trade_date"] >= model_date) & (shocked["trade_date"] < value_date)
    shocked.loc[after, "spread_bps"] += 100
    table = estimate_spreads(estimator, market.bonds, value_date, shocked)
    moved = table["bond_id"].isin(shocked.loc[after, "bond_id"])
    assert moved.sum() >= 10
    assert table.loc[moved, "suspect_last_trade"].mean() < 0.05


def test_a_single_fat_finger_is_still_caught(small_market):
    market, _, spread_trades, _ = small_market
    model_date = pd.Timestamp(sorted(spread_trades["trade_date"].unique())[-20])
    estimator = fit_estimator(spread_trades, model_date)
    value_date = model_date + pd.Timedelta(days=10)
    bad = spread_trades.copy()
    after = bad.index[(bad["trade_date"] >= model_date) & (bad["trade_date"] < value_date)]
    last_of_bond = bad.loc[after].sort_values("trade_date").groupby("bond_id").tail(1).index[0]
    bad.loc[last_of_bond, "spread_bps"] += 800  # one absurd print
    table = estimate_spreads(estimator, market.bonds, value_date, bad).set_index("bond_id")
    assert table.loc[bad.loc[last_of_bond, "bond_id"], "suspect_last_trade"]
