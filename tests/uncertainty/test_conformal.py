"""Range calculator: the quantile rule, real coverage, warm-up and memory window."""

import math

import numpy as np
import pytest

from illiquid.uncertainty import ConformalCalibrator, conformal_quantile
from illiquid.uncertainty.conformal import WARM_UP_Z


def test_quantile_rule_on_a_known_list():
    scores = [1, 2, 3, 4, 5, 6, 7, 8, 9]
    assert conformal_quantile(scores, 0.90) == 9  # ceil(10 x 0.9) = 9th smallest
    assert conformal_quantile(scores, 0.50) == 5  # ceil(10 x 0.5) = 5th smallest


def test_quantile_never_infinite():
    assert conformal_quantile([0.3, 0.1], 0.95) == 0.3  # would need the 3rd of 2 scores


def test_warm_up_uses_textbook_values_and_says_so():
    cal = ConformalCalibrator()
    for s in [0.5] * 10:
        cal.record(s)
    assert not cal.is_calibrated
    assert cal.multiplier(0.90) == WARM_UP_Z[0.90]


@pytest.mark.parametrize("level", [0.50, 0.80, 0.90, 0.95])
def test_real_coverage_matches_the_promise(level):
    # Mistakes come from the same source every day (exchangeable: the one case where the textbook promise holds exactly).
    rng = np.random.default_rng(1)
    cal = ConformalCalibrator(window=500)
    for s in np.abs(rng.standard_t(df=5, size=500)):  # fat-tailed, not normal
        cal.record(float(s))
    hits = 0
    trials = 4000
    for s in np.abs(rng.standard_t(df=5, size=trials)):
        hits += s <= cal.multiplier(level)
        cal.record(float(s))
    coverage = hits / trials
    assert coverage == pytest.approx(level, abs=0.025)


def test_higher_level_means_wider_range():
    rng = np.random.default_rng(2)
    cal = ConformalCalibrator()
    for s in np.abs(rng.normal(size=300)):
        cal.record(float(s))
    m = cal.multipliers()
    assert m[0.50] < m[0.80] < m[0.90] < m[0.95]


def test_only_recent_mistakes_count():
    cal = ConformalCalibrator(window=100)
    for _ in range(100):
        cal.record(10.0)  # old, big mistakes
    for _ in range(100):
        cal.record(1.0)   # recent, small mistakes
    assert cal.multiplier(0.90) == 1.0


@pytest.mark.parametrize("bad", [-1.0, math.nan, math.inf])
def test_bad_scores_are_rejected(bad):
    with pytest.raises(ValueError):
        ConformalCalibrator().record(bad)
