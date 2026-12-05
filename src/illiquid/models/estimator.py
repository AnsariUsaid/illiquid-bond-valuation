"""Steps 2 + 3 + 4 together: a spread guess and its uncertainty for every bond.

Usage:
    estimator = fit_estimator(spread_trades, model_date)              # train (past data only)
    table = estimate_spreads(estimator, bonds, value_date, spread_trades)

The estimator can be reused for a few days after `model_date`: trades that happen in
between are still used as "last trades" even though the model is not retrained.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from illiquid.models.blend import TrustParams, blend, estimate_trust
from illiquid.models.spread_model import (
    OUTLIER_SIGMAS,
    TRAINING_WINDOW_DAYS,
    SpreadModel,
    fit_spread_model,
)


@dataclass
class SpreadEstimator:
    model: SpreadModel
    trust: TrustParams

    def own_gaps(self, trades: pd.DataFrame) -> np.ndarray:
        """How far each trade sat from the model guess for that bond on that day."""
        expected = self.model.base_spread(trades, trades["trade_date"]) + self.model.company_correction(trades["issuer_id"])
        return trades["spread_bps"].to_numpy() - expected


def fit_estimator(spread_trades: pd.DataFrame, model_date: pd.Timestamp) -> SpreadEstimator:
    """Train the spread model and learn how fast trust in a last trade fades."""
    model = fit_spread_model(spread_trades, model_date)
    recent = spread_trades[
        (spread_trades["trade_date"] < model_date)
        & (spread_trades["trade_date"] >= model_date - pd.Timedelta(days=TRAINING_WINDOW_DAYS))
    ]
    estimator = SpreadEstimator(model, trust=TrustParams(1.0, 1.0))  # placeholder until learned
    gaps = recent[["bond_id", "trade_date"]].assign(own_gap_bps=estimator.own_gaps(recent))
    estimator.trust = estimate_trust(gaps)
    return estimator


def estimate_spreads(
    estimator: SpreadEstimator, bonds: pd.DataFrame, value_date: pd.Timestamp, spread_trades: pd.DataFrame
) -> pd.DataFrame:
    """Spread guess and uncertainty for every bond alive on `value_date`.

    Only trades strictly before `value_date` are used.
    A last trade further than OUTLIER_SIGMAS x the typical error from the model is treated as a
    suspect (fat-finger) print: it is ignored and the bond falls back to the model guess.

    Columns: bond_id, model_bps, company_bps, own_gap_bps, days_since_trade, suspect_last_trade, trust, spread_bps,
             sigma_bps     unsureness of the fair spread
             trade_sd_bps  unsureness of where the NEXT TRADE will land = sqrt(sigma^2 + trade noise),
                           used for the calibrated ranges because trades are what we can check
    """
    alive = bonds[(bonds["issue_date"] <= value_date) & (bonds["maturity_date"] > value_date)].reset_index(drop=True)
    model = estimator.model

    out = pd.DataFrame({"bond_id": alive["bond_id"]})
    out["model_bps"] = model.base_spread(alive, value_date)
    out["company_bps"] = model.company_correction(alive["issuer_id"])

    past = spread_trades[spread_trades["trade_date"] < value_date]
    last = past.sort_values("trade_date", kind="stable").groupby("bond_id").tail(1).set_index("bond_id")
    last_gap = pd.Series(estimator.own_gaps(last), index=last.index) if len(last) else pd.Series(dtype=float)
    out["own_gap_bps"] = out["bond_id"].map(last_gap)
    out["days_since_trade"] = (value_date - out["bond_id"].map(last["trade_date"])).dt.days

    # Ignore absurd last trades: they would drag the price until the bond trades again.
    limit = OUTLIER_SIGMAS * np.sqrt(model.model_sigma_bps**2 + estimator.trust.noise_var)
    out["suspect_last_trade"] = out["own_gap_bps"].abs() > limit
    usable_gap = out["own_gap_bps"].where(~out["suspect_last_trade"])

    guess, variance, trust = blend(
        out["model_bps"] + out["company_bps"],
        model.model_sigma_bps**2,
        usable_gap,
        out["days_since_trade"],
        estimator.trust,
    )
    out["trust"] = trust
    out["spread_bps"] = guess
    out["sigma_bps"] = np.sqrt(variance)
    out["trade_sd_bps"] = np.sqrt(variance + estimator.trust.noise_var)
    return out
