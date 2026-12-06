"""Stress tests: the WHOLE engine on deliberately nasty practice markets.

Each test builds a market with one problem baked in (a shock, fat-finger trades, tiny or
messy data, missing curve days) and checks that the engine still behaves. Thresholds come
from measured runs, with a safety margin.
"""

import json

import numpy as np
import pandas as pd
import pytest

from illiquid.data.simulator import SimulationConfig, simulate_market, write_market
from illiquid.engine import run_pipeline, write_outputs
from illiquid.evaluation.metrics import summary_text
from illiquid.uncertainty import LEVELS
from illiquid.uncertainty.intervals import level_name


def build(folder, config, change=None):
    market = simulate_market(config)
    if change:
        change(market)
    write_market(market, folder)
    return folder


def check_valuations(valuations, bonds, value_date):
    """Invariants every final valuation must satisfy, whatever the input."""
    v = valuations
    assert v["bond_id"].is_unique
    alive = bonds[(bonds["issue_date"] <= value_date) & (bonds["maturity_date"] > value_date)]
    assert set(v["bond_id"]) == set(alive["bond_id"])  # every live bond, exactly once
    assert np.isfinite(v["price"]).all() and (v["price"] > 0).all()
    names = [level_name(level) for level in LEVELS]  # 50, 80, 90, 95: narrowest first
    assert (v[f"price_low_{names[0]}"] < v["price"]).all() and (v["price"] < v[f"price_high_{names[0]}"]).all()
    for narrow, wide in zip(names, names[1:], strict=False):  # neighbouring levels
        assert (v[f"price_low_{wide}"] <= v[f"price_low_{narrow}"]).all()
        assert (v[f"price_high_{narrow}"] <= v[f"price_high_{wide}"]).all()


# --- A sudden market-wide shock -------------------------------------------------

def test_coverage_recovers_after_a_market_shock(tmp_path):
    config = SimulationConfig(seed=21, n_issuers=30, n_bonds=100, n_days=200, shock_day=110, shock_bps=120)
    result = run_pipeline(build(tmp_path, config))
    log = result.backtest.trade_log
    log = log[log["calibrated"]]
    days = pd.bdate_range(config.start, periods=config.n_days)
    before = log[log["date"] < days[110]]["inside_90"].mean()
    just_after = log[(log["date"] >= days[110]) & (log["date"] < days[125])]["inside_90"].mean()
    settled = log[log["date"] >= days[150]]["inside_90"].mean()
    assert just_after < before - 0.08          # the shock really hurt (measured: 91% -> 74%)
    assert settled == pytest.approx(0.90, abs=0.05)  # and the ranges recovered (measured: 91%)


# --- Fat-finger trades ------------------------------------------------------------

def _fat_fingers(market):
    rng = np.random.default_rng(0)
    rows = rng.choice(len(market.trades), size=int(0.02 * len(market.trades)), replace=False)
    market.trades.loc[rows, "clean_price"] *= np.where(rng.random(len(rows)) < 0.5, 1.08, 0.92)


def test_fat_finger_trades_barely_move_prices(tmp_path):
    config = SimulationConfig(seed=22, n_issuers=30, n_bonds=100, n_days=160)
    clean = run_pipeline(build(tmp_path / "clean", config))
    dirty = run_pipeline(build(tmp_path / "dirty", config, _fat_fingers))
    clean_error = clean.metrics["vs_truth"]["model_mae_bps"]
    dirty_error = dirty.metrics["vs_truth"]["model_mae_bps"]
    assert dirty_error < clean_error * 1.15     # measured: +8% (it was +28% before the outlier guard)
    log = dirty.backtest.trade_log
    assert (log["guess_price"] - log["actual_price"]).abs().median() < (log["peer_price"] - log["actual_price"]).abs().median()


# --- Too little data, messy data, missing curve days -------------------------------

def test_tiny_market_still_runs_and_is_honest_about_warm_up(tmp_path):
    result = run_pipeline(build(tmp_path, SimulationConfig(seed=23, n_issuers=8, n_bonds=15, n_days=60)))
    check_valuations(result.valuations, result.market.bonds, pd.Timestamp(result.metrics["run"]["value_date"]))
    assert not result.valuations["calibrated"].all()  # too few mistakes yet: ranges are flagged, not passed off


def test_too_little_history_gives_valid_json_not_nan(tmp_path):
    # So short that no range is calibrated: every coverage number is "no data".
    # That used to come out as NaN, which made metrics.json invalid JSON and the web API crash.
    result = run_pipeline(build(tmp_path / "in", SimulationConfig(seed=1, n_issuers=8, n_bonds=20, n_days=25)))
    assert result.metrics["vs_trades"]["ranges"]["n"] == 0
    write_outputs(result, tmp_path / "out")

    def refuse(value):
        raise AssertionError(f"metrics.json contains {value}")

    metrics = json.loads((tmp_path / "out" / "metrics.json").read_text(), parse_constant=refuse)
    assert metrics["vs_trades"]["ranges"]["coverage"]["90"] is None
    assert "nan" not in summary_text(metrics).lower()


def test_messy_files_are_cleaned_and_reported(tmp_path):
    folder = build(tmp_path, SimulationConfig(seed=24, n_issuers=20, n_bonds=50, n_days=90))
    bonds = (folder / "bonds.csv").read_text().splitlines()
    first = bonds[1].split(",")
    percent = first.copy()
    percent[0], percent[4] = "BADPCT", "8.5"            # coupon written as a percent
    duplicate = bonds[2]                                 # same bond twice
    (folder / "bonds.csv").write_text("\n".join(bonds + [",".join(percent), duplicate]) + "\n")
    trades = (folder / "trades.csv").read_text().splitlines()
    extra = ["2024-02-30,B0001,99.5,10", "2024-03-01,NOPE,99.5,10", "2024-03-01,B0001,-4,10"]
    (folder / "trades.csv").write_text("\n".join(trades + extra) + "\n")

    result = run_pipeline(folder)
    reasons = " | ".join(p.reason for p in result.market.problems)
    assert len(result.market.problems) == 5
    for expected in ["looks like a percent", "duplicate bond_id", "not YYYY-MM-DD", "not found", "clean_price"]:
        assert expected in reasons
    check_valuations(result.valuations, result.market.bonds, pd.Timestamp(result.metrics["run"]["value_date"]))


def test_missing_curve_days_use_the_latest_earlier_curve(tmp_path):
    def drop_curve_days(market):
        dates = market.curve_points["date"].unique()
        rng = np.random.default_rng(1)
        keep = set(dates[:1]) | set(rng.choice(dates[1:], size=int(0.7 * (len(dates) - 1)), replace=False))
        market.curve_points = market.curve_points[market.curve_points["date"].isin(keep)]

    result = run_pipeline(build(tmp_path, SimulationConfig(seed=25, n_issuers=20, n_bonds=50, n_days=90), drop_curve_days))
    check_valuations(result.valuations, result.market.bonds, pd.Timestamp(result.metrics["run"]["value_date"]))
    # Every trade after the warm-up must be replayed, even on days with no curve row.
    # (Before the fix only 128 of 199 were: trades on curve-less days were silently skipped.)
    warm_up_end = pd.Timestamp(result.curves.dates[0]) + pd.Timedelta(days=30)
    eligible = result.spread_trades[result.spread_trades["trade_date"] >= warm_up_end]
    assert len(result.backtest.trade_log) >= 0.95 * len(eligible)


# --- End to end: repeatable, no peeking, invariants -----------------------------------

@pytest.fixture(scope="module")
def plain_market(tmp_path_factory):
    return build(tmp_path_factory.mktemp("plain"), SimulationConfig(seed=26, n_issuers=25, n_bonds=70, n_days=110))


def test_same_files_give_identical_results(plain_market):
    first = run_pipeline(plain_market)
    second = run_pipeline(plain_market)
    pd.testing.assert_frame_equal(first.valuations, second.valuations)
    assert first.metrics == second.metrics


def test_data_after_the_valuation_date_changes_nothing(plain_market, tmp_path):
    as_of = "2024-04-15"
    before = run_pipeline(plain_market, as_of=as_of)

    poisoned = tmp_path / "poisoned"
    poisoned.mkdir()
    for name in ["bonds.csv", "truth.csv"]:
        (poisoned / name).write_text((plain_market / name).read_text())
    trades = pd.read_csv(plain_market / "trades.csv")
    trades.loc[trades["trade_date"] >= as_of, "clean_price"] = 50.0      # absurd future prices
    trades.to_csv(poisoned / "trades.csv", index=False)
    curve = pd.read_csv(plain_market / "riskfree_curve.csv")
    curve.loc[curve["date"] >= as_of, "zero_rate"] = 0.30                # absurd future rates
    curve.to_csv(poisoned / "riskfree_curve.csv", index=False)

    after = run_pipeline(poisoned, as_of=as_of)
    pd.testing.assert_frame_equal(before.valuations, after.valuations)


def test_final_valuations_obey_every_invariant(plain_market):
    result = run_pipeline(plain_market)
    check_valuations(result.valuations, result.market.bonds, pd.Timestamp(result.metrics["run"]["value_date"]))
