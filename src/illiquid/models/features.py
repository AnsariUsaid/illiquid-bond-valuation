"""Features: the facts about a bond, on a given date, that the model learns from.

We deliberately do NOT use the bond id or company id as features: the model would
just memorise names (overfitting). Company and bond differences are handled by
separate corrections instead.
"""

import numpy as np
import pandas as pd

from illiquid.data.schema import RATING_SCALE, SENIORITIES

FEATURE_COLUMNS = ["rating_score", "sector", "seniority", "years_left", "log_issue_size", "coupon_rate", "age_days"]

RATING_SCORE = {rating: i for i, rating in enumerate(RATING_SCALE)}  # AAA = 0, AA+ = 1, ... D = 17


def make_features(rows: pd.DataFrame, on_dates, model_date: pd.Timestamp, sectors: list[str]) -> pd.DataFrame:
    """Build the model's input table.

    rows        bond details, one row per bond or per trade (needs the bonds.csv columns)
    on_dates    the date each row is about: its trade date, or the valuation date
    model_date  the model's "today"; age_days = how long before today each row is
    sectors     sector names seen in training; any other sector becomes "unknown" (missing)
    """
    on_dates = pd.Series(pd.to_datetime(on_dates), index=rows.index) if np.ndim(on_dates) else \
        pd.Series(pd.Timestamp(on_dates), index=rows.index)

    features = pd.DataFrame(index=rows.index)
    features["rating_score"] = rows["rating"].map(RATING_SCORE)
    known_sector = rows["sector"].where(rows["sector"].isin(sectors))  # unseen sector -> missing
    features["sector"] = pd.Categorical(known_sector, categories=sectors)
    features["seniority"] = pd.Categorical(rows["seniority"], categories=SENIORITIES)
    features["years_left"] = (rows["maturity_date"] - on_dates).dt.days / 365
    features["log_issue_size"] = np.log(rows["issue_size"])
    features["coupon_rate"] = rows["coupon_rate"]
    features["age_days"] = (model_date - on_dates).dt.days.clip(lower=0)
    return features[FEATURE_COLUMNS]
