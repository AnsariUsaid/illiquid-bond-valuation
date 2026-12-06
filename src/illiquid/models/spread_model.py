"""The "similar bonds" model plus the company correction.

Step 2  A gradient-boosted tree model learns, from recent trades, how a bond's spread
        depends on its rating, sector, seniority, remaining maturity, issue size,
        coupon and the age of the trade. It can then guess the spread of ANY bond,
        even one that has never traded.

Step 3  Some companies always trade a little above or below what the model expects.
        We measure that gap from the company's own trades, and pull it towards zero
        when there are only a few of them ("shrinkage"):

            correction = n / (n + K) x average gap        n = number of trades, K = 5

        1 trade  -> trust 1/6 of the gap.   25 trades -> trust 25/30 of it.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from illiquid.data.loader import DataError
from illiquid.models.features import make_features

TRAINING_WINDOW_DAYS = 90   # learn from the last 90 days of trades
HALF_LIFE_DAYS = 30         # a trade's weight halves every 30 days
COMPANY_SHRINK_K = 5        # the K in n / (n + K)
# A gap beyond 6x the typical error is a suspect (fat-finger) trade. Chosen by measurement:
# 4x and 5x also threw away genuine fat-tailed trades.
OUTLIER_SIGMAS = 6.0
MIN_TRAINING_TRADES = 10


@dataclass
class SpreadModel:
    model_date: pd.Timestamp
    regressor: HistGradientBoostingRegressor
    sectors: list[str]
    company_correction_bps: dict[str, float]
    model_sigma_bps: float  # typical size of the model's error after the company correction

    def base_spread(self, rows: pd.DataFrame, on_dates) -> np.ndarray:
        """Step 2 guess (bps) for each row, as of each row's date."""
        return self.regressor.predict(make_features(rows, on_dates, self.model_date, self.sectors))

    def company_correction(self, issuer_ids: pd.Series) -> np.ndarray:
        """Step 3 correction (bps). Companies with no recent trades get 0."""
        return issuer_ids.map(self.company_correction_bps).fillna(0.0).to_numpy()


def fit_spread_model(spread_trades: pd.DataFrame, model_date: pd.Timestamp) -> SpreadModel:
    """Train on trades from the 90 days strictly BEFORE `model_date`."""
    recent = spread_trades[
        (spread_trades["trade_date"] < model_date)
        & (spread_trades["trade_date"] >= model_date - pd.Timedelta(days=TRAINING_WINDOW_DAYS))
    ]
    if len(recent) < MIN_TRAINING_TRADES:
        raise DataError(f"need at least {MIN_TRAINING_TRADES} recent trades to train, got {len(recent)}")

    sectors = sorted(recent["sector"].unique())
    features = make_features(recent, recent["trade_date"], model_date, sectors)
    weights = 0.5 ** (features["age_days"] / HALF_LIFE_DAYS)

    regressor = HistGradientBoostingRegressor(
        loss="absolute_error",      # aims at the median: a few crazy trades cannot drag it around
        learning_rate=0.1,          # 60 rounds at 0.1: same accuracy as 200 at 0.05, 3x faster
        max_iter=60,
        max_leaf_nodes=15,
        min_samples_leaf=min(20, max(3, len(recent) // 10)),
        early_stopping=False,       # always train the same way -> same model for the same data
        random_state=0,
    )
    regressor.fit(features, recent["spread_bps"], sample_weight=weights)

    # Company correction: shrunk weighted average of each company's gaps.
    gaps = recent["spread_bps"].to_numpy() - regressor.predict(features)
    # Clip extreme gaps first ("winsorising"): one fat-finger trade must not skew a company's average.
    typical = max(1.4826 * float(np.median(np.abs(gaps))), 1.0)
    clipped = np.clip(gaps, -OUTLIER_SIGMAS * typical, OUTLIER_SIGMAS * typical)
    table = pd.DataFrame({"issuer_id": recent["issuer_id"].to_numpy(), "gap": clipped, "w": weights.to_numpy()})
    corrections = {}
    for issuer, group in table.groupby("issuer_id"):
        average_gap = np.average(group["gap"], weights=group["w"])
        n = len(group)
        corrections[issuer] = float(n / (n + COMPANY_SHRINK_K) * average_gap)

    # Typical leftover error, measured robustly (median-based, so outliers do not inflate it).
    leftover = gaps - table["issuer_id"].map(corrections).to_numpy()
    sigma = max(1.4826 * float(np.median(np.abs(leftover))), 1.0)

    return SpreadModel(model_date, regressor, sectors, corrections, sigma)
