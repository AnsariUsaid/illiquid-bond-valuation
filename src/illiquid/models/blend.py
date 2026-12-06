"""Step 4: blend the model's guess with the bond's own last trade.

Two guesses for today's spread, each with a variance (how unsure it is):

    model guess      model + company correction            variance = model_var
    last-trade guess model guess + the bond's own gap       variance = noise_var + drift_var_per_day x days

    "own gap" = how far the bond's last trade sat from the model (beyond the company correction).

The best combination of two independent guesses weights each by 1 / variance:

    trust          = model_var / (model_var + trade_var)          between 0 and 1
    final guess    = model guess + trust x own gap
    final variance = 1 / (1 / model_var + 1 / trade_var)          always below both

A bond that never traded just keeps the model guess (trust = 0).

Learned trust. The formula above rests on a simple story (a trade's gap fades like a random
walk). Checked out of sample, that story was wrong: the fitted drift hit its floor almost
every time, so trust came out ~0.42 for a trade from yesterday and from last year alike.
So once there is enough evidence, trust is LEARNED from our own past guesses instead, per
staleness group (see TrustLearner): how much of a bond's last-trade gap actually showed up
again in its next trade. The formula is only the starting point until then.
"""

from collections import deque
from dataclasses import dataclass

import numpy as np
import pandas as pd

MAX_PAIR_GAP_DAYS = 120  # only compare trades of the same bond that are at most 120 days apart
MIN_PAIRS = 30


@dataclass(frozen=True)
class TrustParams:
    noise_var: float          # bps^2: how noisy a single trade price is
    drift_var_per_day: float  # bps^2 per day: how fast a bond's own gap wanders


DEFAULT_TRUST = TrustParams(noise_var=15.0**2, drift_var_per_day=2.0**2)


def estimate_trust(gaps: pd.DataFrame) -> TrustParams:
    """Learn noise and drift from pairs of consecutive trades of the same bond.

    `gaps` has columns bond_id, trade_date, own_gap_bps. For two trades `days` apart,
    the change in gap has (on average) squared size

        change^2  ~  2 x noise_var + drift_var_per_day x days

    (each trade brings its own noise, and the gap wanders in between). A straight
    line through (days, change^2) gives both numbers: the intercept is 2 x noise_var,
    the slope is drift_var_per_day.
    """
    ordered = gaps.sort_values(["bond_id", "trade_date"], kind="stable")
    same_bond = ordered["bond_id"].eq(ordered["bond_id"].shift())
    change = ordered["own_gap_bps"].diff()[same_bond]
    days = ordered["trade_date"].diff().dt.days[same_bond]

    keep = (days > 0) & (days <= MAX_PAIR_GAP_DAYS)
    change, days = change[keep], days[keep]
    # Drop the most extreme 1% of changes: a single crazy trade should not set the noise level.
    if len(change) > 0:
        normal = change.abs() <= change.abs().quantile(0.99)
        change, days = change[normal], days[normal]
    if len(change) < MIN_PAIRS:
        return DEFAULT_TRUST

    slope, intercept = np.polyfit(days.to_numpy(float), (change**2).to_numpy(float), deg=1)
    return TrustParams(noise_var=max(intercept / 2, 1.0), drift_var_per_day=max(slope, 0.01))


def blend(model_guess, model_var: float, own_gap, days_since_trade, trust_params: TrustParams, learned_trust=None):
    """Combine the two guesses. Returns (final guess, final variance, trust), all arrays.

    Bonds without a previous trade have own_gap = NaN; they get trust 0 and keep the model guess.
    learned_trust (optional, one value per bond, NaN = none yet) replaces the formula's trust.

    The final variance is model_var x (1 - trust). With the formula's trust this is exactly
    1 / (1/model_var + 1/trade_var); with a learned trust it stays consistent with it.
    """
    model_guess = np.asarray(model_guess, dtype=float)
    own_gap = np.asarray(own_gap, dtype=float)
    days = np.asarray(days_since_trade, dtype=float)
    has_trade = ~np.isnan(own_gap)

    trade_var = trust_params.noise_var + trust_params.drift_var_per_day * np.where(has_trade, days, 0.0)
    trust = model_var / (model_var + trade_var)
    if learned_trust is not None:
        learned = np.asarray(learned_trust, dtype=float)
        trust = np.where(np.isnan(learned), trust, learned)
    trust = np.where(has_trade, trust, 0.0)
    final_guess = model_guess + trust * np.where(has_trade, own_gap, 0.0)
    final_var = model_var * (1.0 - trust)
    return final_guess, final_var, trust


class TrustLearner:
    """Learns trust in a last trade from our own past guesses, one value per staleness group.

    For every replayed trade of a bond that had a usable last trade we know, out of sample:
        gap    how far that last trade sat from the model         (known when guessing)
        error  how far today's trade sat from the model           (known after the trade)
    The trust that would have made the smallest squared errors is the slope of a straight
    line through the origin (least squares):

        trust = sum(gap x error) / sum(gap^2)        kept between 0 and 1

    Only the most recent pairs are kept, so trust can follow a changing market.
    """

    def __init__(self, groups, window: int = 1000, min_pairs: int = 50):
        self.min_pairs = min_pairs
        self.pairs = {name: deque(maxlen=window) for name in groups}

    def record(self, group: str, gap: float, error: float) -> None:
        if np.isfinite(gap) and np.isfinite(error):
            self.pairs[group].append((gap, error))

    def trust(self) -> dict[str, float]:
        """Learned trust per group; NaN for a group without enough evidence yet."""
        out = {}
        for group, pairs in self.pairs.items():
            if len(pairs) < self.min_pairs:
                out[group] = float("nan")
                continue
            gap, error = np.array(pairs).T
            error = np.clip(error, *np.percentile(error, [1, 99]))  # one crazy trade must not decide
            out[group] = float(np.clip((gap * error).sum() / max((gap**2).sum(), 1e-9), 0.0, 1.0))
        return out
