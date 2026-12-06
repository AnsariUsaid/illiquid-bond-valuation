"""Self-correction (ACI): recovers after the market changes, harmless when it does not."""

import numpy as np
import pytest

from illiquid.uncertainty import AdaptiveConformalCalibrator, ConformalCalibrator


def _coverage(calibrator, scores, level):
    hits = 0
    for s in scores:
        hits += s <= calibrator.multiplier(level)
        calibrator.record(float(s))
    return hits / len(scores)


def _warm(calibrator, scores):
    for s in scores:
        calibrator.record(float(s))
    return calibrator


def test_recovers_faster_than_plain_conformal_after_a_shock():
    rng = np.random.default_rng(3)
    calm = np.abs(rng.normal(0, 1.0, 500))
    stormy = np.abs(rng.normal(0, 2.5, 300))  # mistakes suddenly 2.5x bigger
    plain = _coverage(_warm(ConformalCalibrator(), calm), stormy, 0.90)
    adaptive = _coverage(_warm(AdaptiveConformalCalibrator(), calm), stormy, 0.90)
    assert adaptive > plain + 0.05
    assert adaptive > 0.80


def test_keeps_its_promise_when_nothing_changes():
    rng = np.random.default_rng(4)
    cal = _warm(AdaptiveConformalCalibrator(), np.abs(rng.normal(size=500)))
    assert _coverage(cal, np.abs(rng.normal(size=4000)), 0.90) == pytest.approx(0.90, abs=0.025)


def test_a_miss_widens_and_a_hit_narrows():
    cal = _warm(AdaptiveConformalCalibrator(gamma=0.01), np.linspace(0.01, 1.0, 100))
    start = cal.miss_rate[0.90]
    cal.record(50.0)  # far outside the range: a miss
    after_miss = cal.miss_rate[0.90]
    cal.record(0.0)   # inside: a hit
    assert after_miss < start  # lower working miss rate -> wider ranges
    assert cal.miss_rate[0.90] > after_miss


def test_no_self_correction_during_warm_up():
    cal = AdaptiveConformalCalibrator()
    cal.record(100.0)
    assert cal.miss_rate[0.90] == pytest.approx(0.10)


def test_a_miss_is_judged_against_the_range_that_was_issued():
    # Same-day scores move the multiplier as they are recorded; a miss must be judged against
    # the range given out that morning, not against the already-moved one.
    cal = _warm(AdaptiveConformalCalibrator(), np.abs(np.random.default_rng(3).normal(size=500)))
    issued = cal.multipliers()
    before = dict(cal.miss_rate)
    score = issued[0.90] * 0.999  # just inside the issued 90% range: a hit
    for _ in range(3):
        cal.record(score, issued=issued)
    assert cal.miss_rate[0.90] == pytest.approx(before[0.90] + 3 * cal.gamma * (1 - 0.90))
