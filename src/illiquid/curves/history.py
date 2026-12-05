"""Risk-free curves over time, with a lookup that never uses future data.

Rates move every day, so we fit one curve per date. When valuing a bond on date D
we use the latest curve on or before D. Using a later curve would leak future
information into the valuation (look-ahead bias) and make backtests look better
than they really are.
"""

from bisect import bisect_right
from datetime import date

import pandas as pd

from illiquid.curves.nelson_siegel import NelsonSiegelCurve, fit_nelson_siegel


class CurveHistory:
    """Fitted curves keyed by date."""

    def __init__(self, curves: dict[date, NelsonSiegelCurve]):
        if not curves:
            raise ValueError("CurveHistory needs at least one curve")
        self._dates = sorted(curves)
        self._curves = curves

    @property
    def dates(self) -> list[date]:
        return list(self._dates)

    def curve_on(self, as_of: date) -> NelsonSiegelCurve:
        """The latest curve dated on or before `as_of`."""
        position = bisect_right(self._dates, as_of)  # how many curve dates are <= as_of
        if position == 0:
            raise ValueError(f"no risk-free curve on or before {as_of}; first curve is {self._dates[0]}")
        return self._curves[self._dates[position - 1]]


def fit_curve_history(points: pd.DataFrame) -> CurveHistory:
    """Fit one Nelson-Siegel curve per date.

    `points` has one row per published rate, with columns:
        date         the publication date
        tenor_years  maturity in years
        zero_rate    continuously compounded zero rate, as a decimal
    """
    required = {"date", "tenor_years", "zero_rate"}
    missing = required - set(points.columns)
    if missing:
        raise ValueError(f"curve points are missing columns: {sorted(missing)}")

    curves = {}
    for day, rows in points.groupby("date", sort=True):
        try:
            curves[pd.Timestamp(day).date()] = fit_nelson_siegel(rows["tenor_years"], rows["zero_rate"])
        except ValueError as error:
            raise ValueError(f"cannot fit the risk-free curve for {day}: {error}") from error
    return CurveHistory(curves)
