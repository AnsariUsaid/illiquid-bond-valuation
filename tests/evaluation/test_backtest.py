"""Walk-forward backtest: honest ranges, beats baselines, never peeks, repeatable."""

import math

import pandas as pd
import pytest

from illiquid.evaluation.backtest import run_backtest
from illiquid.evaluation.metrics import build_metrics, summary_text

GUESS_COLUMNS = ["date", "bond_id", "guess_spread_bps", "trade_sd_bps", "guess_price",
                 "peer_spread_bps", "half_width_bps_90", "calibrated"]


@pytest.fixture(scope="module")
def result(small_market):
    market, curves, spread_trades, _ = small_market
    return run_backtest(market.bonds, spread_trades, curves, market.truth)


def test_produces_both_logs(result):
    assert len(result.trade_log) > 500
    assert len(result.truth_log) > 500
    assert any(c.is_calibrated for c in result.calibrators.values())


def test_ranges_are_honest_on_unseen_trades(result):
    metrics = build_metrics(result.trade_log, result.truth_log)
    coverage = metrics["vs_trades"]["ranges"]["coverage"]
    assert coverage["90"] == pytest.approx(0.90, abs=0.04)
    assert coverage["50"] == pytest.approx(0.50, abs=0.06)


def test_model_beats_both_baselines(result):
    accuracy = build_metrics(result.trade_log, result.truth_log)["vs_trades"]["accuracy"]
    assert accuracy["all_trades"]["model_mae_price"] < accuracy["all_trades"]["peer_mae_price"]
    with_last = accuracy["trades_with_a_previous_trade"]
    assert with_last["model_mae_price"] < with_last["last_price_mae_price"]


def test_true_value_is_covered_at_least_as_often_as_promised(result):
    # Ranges target noisy trades, so the (less noisy) true value should be covered more often.
    truth = build_metrics(result.trade_log, result.truth_log)["vs_truth"]
    assert truth["coverage"]["90"] >= 0.88


def test_never_peeks_at_the_future(small_market, result):
    market, curves, spread_trades, _ = small_market
    cutoff = pd.Timestamp(sorted(result.trade_log["date"].unique())[len(result.trade_log["date"].unique()) // 2])
    poisoned = spread_trades.copy()
    future = poisoned["trade_date"] >= cutoff
    poisoned.loc[future, "spread_bps"] += 5_000  # wildly wrong trades from the cutoff on
    replay = run_backtest(market.bonds, poisoned, curves, market.truth)
    # Every guess (and range) made up to and including the cutoff day must be unchanged.
    before = result.trade_log[result.trade_log["date"] <= cutoff][GUESS_COLUMNS].reset_index(drop=True)
    after = replay.trade_log[replay.trade_log["date"] <= cutoff][GUESS_COLUMNS].reset_index(drop=True)
    pd.testing.assert_frame_equal(before, after)


def test_same_input_gives_same_results(small_market, result):
    market, curves, spread_trades, _ = small_market
    again = run_backtest(market.bonds, spread_trades, curves, market.truth)
    pd.testing.assert_frame_equal(result.trade_log, again.trade_log)


def test_works_without_an_answer_key(small_market):
    market, curves, spread_trades, _ = small_market
    no_truth = run_backtest(market.bonds, spread_trades, curves, truth=None)
    metrics = build_metrics(no_truth.trade_log, no_truth.truth_log)
    assert "vs_truth" not in metrics
    assert "SCORECARD vs next trades" in summary_text(metrics)


def test_too_short_history_raises(small_market):
    # Nothing after the 30-day warm-up (no curve, no trade): there is nothing to replay.
    market, curves, spread_trades, _ = small_market
    from illiquid.curves import CurveHistory
    short = CurveHistory({d: curves.curve_on(d) for d in curves.dates[:5]})
    early_trades = spread_trades[spread_trades["trade_date"] <= pd.Timestamp(curves.dates[4])]
    with pytest.raises(ValueError):
        run_backtest(market.bonds, early_trades, short)


def test_short_curve_history_still_replays_later_trades(small_market):
    # A curve file that stops early is not fatal: later trades use the latest earlier curve.
    market, curves, spread_trades, _ = small_market
    from illiquid.curves import CurveHistory
    short = CurveHistory({d: curves.curve_on(d) for d in curves.dates[:40]})
    result = run_backtest(market.bonds, spread_trades, short)
    assert result.trade_log["date"].max() > pd.Timestamp(curves.dates[39])


def test_every_staleness_group_is_honest_not_just_the_average(result):
    # The overall average once hid stale bonds at 83% and fresh ones at 92%.
    # With one calibrator per group, each group with enough trades must be near 90% itself.
    log = result.trade_log[result.trade_log["calibrated"]]
    checked = 0
    for group, part in log.groupby("group"):
        if len(part) >= 150:
            assert part["inside_90"].mean() == pytest.approx(0.90, abs=0.05), group
            checked += 1
    assert checked >= 2


def test_trust_is_learned_from_past_guesses(result):
    # Trust in a last trade comes from out-of-sample evidence, per staleness group,
    # once a group has enough of it (the fixed formula's trust was flat at ~0.42).
    learned = result.trust.trust()
    known = [t for t in learned.values() if not math.isnan(t)]
    assert len(known) >= 2 and all(0 <= t <= 1 for t in known)


def test_coverage_is_reported_by_rating(result):
    by_rating = build_metrics(result.trade_log, result.truth_log)["vs_trades"]["ranges"]["coverage_90_by_rating"]
    assert sum(r["n"] for r in by_rating.values()) == int(result.trade_log["calibrated"].sum())
