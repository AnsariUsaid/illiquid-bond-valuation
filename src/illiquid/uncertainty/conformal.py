"""Calibrated ranges from past mistakes (conformal prediction).

Idea in three lines:
  1. For every past prediction, score how wrong it was relative to its own unsureness:
         score = |actual - guess| / unsureness
  2. Find q, the score that (about) 90% of past mistakes stayed under.
  3. Range = guess +/- q x unsureness.
If the future behaves like the recent past, about 90% of new actual values land inside.

The textbook promise: with n past scores, using the ceil((n + 1) x 0.90)-th smallest score
as q makes the chance of a new value landing inside AT LEAST 90%, for any n (the "+1"
counts the new point itself). That promise needs one condition, "exchangeability": past and
future mistakes come from the same unchanging source, so their order does not matter.
Markets drift, so here the condition only holds roughly and 90% is a target, not a
guarantee. That is why AdaptiveConformalCalibrator (below) nudges the ranges after every
miss or hit: it keeps coverage near 90% on average over time even when the market changes.
"""

import math
from collections import deque

LEVELS = (0.50, 0.80, 0.90, 0.95)
WINDOW = 500        # only the most recent 500 mistakes decide the ranges
MIN_SCORES = 30     # fewer than this -> warm-up ranges, clearly labelled as not calibrated

# Warm-up only: textbook normal-distribution multipliers (z-values) for each level.
WARM_UP_Z = {0.50: 0.6745, 0.80: 1.2816, 0.90: 1.6449, 0.95: 1.9600}


def conformal_quantile(scores, level: float) -> float:
    """The ceil((n + 1) x level)-th smallest score.

    If that position is past the end of the list (too few scores for this level),
    return the largest score instead of infinity, so ranges always stay finite.
    """
    ordered = sorted(scores)
    n = len(ordered)
    if n == 0:
        raise ValueError("need at least one score")
    k = math.ceil((n + 1) * level)
    return ordered[min(max(k, 1), n) - 1]


class ConformalCalibrator:
    """Remembers recent mistakes and turns them into range multipliers for each level."""

    def __init__(self, levels=LEVELS, window: int = WINDOW, min_scores: int = MIN_SCORES):
        self.levels = tuple(levels)
        self.min_scores = min_scores
        self.scores: deque[float] = deque(maxlen=window)  # oldest scores fall out automatically

    @property
    def is_calibrated(self) -> bool:
        return len(self.scores) >= self.min_scores

    def target_level(self, level: float) -> float:
        """The level actually used for the quantile. Plain conformal: the level itself."""
        return level

    def multiplier(self, level: float) -> float:
        """q for one level: range = guess +/- q x unsureness."""
        if not self.is_calibrated:
            return WARM_UP_Z[level]
        return conformal_quantile(self.scores, self.target_level(level))

    def multipliers(self) -> dict[float, float]:
        return {level: self.multiplier(level) for level in self.levels}

    def record(self, score: float) -> None:
        """Add one new mistake (|actual - guess| / unsureness), once the actual value is known."""
        if not math.isfinite(score) or score < 0:
            raise ValueError(f"score must be a finite number >= 0, got {score}")
        self.scores.append(score)


class AdaptiveConformalCalibrator(ConformalCalibrator):
    """Conformal ranges that correct themselves when the market changes.

    Method: Adaptive Conformal Inference (Gibbs & Candes, 2021). For each level we keep a
    working miss rate, starting at the promised one (10% for a 90% range). After every new
    actual value:

        working miss rate  +=  gamma x (promised miss rate - missed)      missed = 1 or 0

    A miss lowers the working miss rate, so the next ranges are wider; a hit raises it a
    tiny bit, so they get narrower. Over time the real share of misses settles at the
    promised one, even if the size of mistakes changes. gamma sets how fast it reacts:
    measured on a 2.5x shock, gamma = 0.01 lifts 90% coverage from 68% (no correction) to
    ~88%, while calm-market widths wobble only ~7%. 0.02 recovers 1 point more but wobbles more.
    """

    def __init__(self, levels=LEVELS, window: int = WINDOW, min_scores: int = MIN_SCORES, gamma: float = 0.01):
        super().__init__(levels, window, min_scores)
        self.gamma = gamma
        self.miss_rate = {level: 1.0 - level for level in self.levels}

    def target_level(self, level: float) -> float:
        return min(max(1.0 - self.miss_rate[level], 0.0), 1.0)

    def record(self, score: float, issued: dict[float, float] | None = None) -> None:
        """Add one mistake and nudge each working miss rate.

        issued: the multipliers of the range that was actually given out (fixed in the morning).
        A miss must be judged against THAT range: earlier scores of the same day have already
        moved the current multipliers. Without it, the current multipliers are used.
        """
        if not math.isfinite(score) or score < 0:
            raise ValueError(f"score must be a finite number >= 0, got {score}")
        if self.is_calibrated:  # no self-correction during warm-up
            for level in self.levels:
                limit = issued[level] if issued is not None else self.multiplier(level)
                missed = 1.0 if score > limit else 0.0
                self.miss_rate[level] += self.gamma * ((1.0 - level) - missed)
        super().record(score)
