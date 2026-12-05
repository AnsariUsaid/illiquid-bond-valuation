"""Curve history: per-date fitting and the no-look-ahead lookup."""

from datetime import date

import pandas as pd
import pytest

from illiquid.bonds import Bond, dirty_price_from_zspread, zspread_from_dirty_price
from illiquid.curves import CurveHistory, NelsonSiegelCurve, fit_curve_history

JAN = NelsonSiegelCurve(0.070, -0.010, 0.005, 2.0)
FEB = NelsonSiegelCurve(0.072, -0.012, 0.006, 2.0)
MAR = NelsonSiegelCurve(0.075, -0.015, 0.004, 2.0)
HISTORY = CurveHistory({date(2025, 1, 1): JAN, date(2025, 2, 1): FEB, date(2025, 3, 1): MAR})


def test_exact_date_uses_that_days_curve():
    assert HISTORY.curve_on(date(2025, 2, 1)) is FEB


def test_between_dates_uses_the_earlier_curve():
    assert HISTORY.curve_on(date(2025, 2, 20)) is FEB


def test_never_uses_a_future_curve():
    # The day before March's curve must still see February's.
    assert HISTORY.curve_on(date(2025, 2, 28)) is FEB


def test_after_last_date_uses_last_curve():
    assert HISTORY.curve_on(date(2026, 1, 1)) is MAR


def test_before_first_curve_raises():
    with pytest.raises(ValueError):
        HISTORY.curve_on(date(2024, 12, 31))


def test_empty_history_raises():
    with pytest.raises(ValueError):
        CurveHistory({})


def _points_for(day: str, curve: NelsonSiegelCurve) -> pd.DataFrame:
    tenors = [0.25, 1, 2, 5, 10, 30]
    return pd.DataFrame({"date": pd.Timestamp(day), "tenor_years": tenors, "zero_rate": [curve(t) for t in tenors]})


def test_fits_one_curve_per_date():
    points = pd.concat([_points_for("2025-01-01", JAN), _points_for("2025-02-01", FEB)])
    history = fit_curve_history(points)
    assert history.dates == [date(2025, 1, 1), date(2025, 2, 1)]
    # tau = 2.0 sits between two grid values, so the fit is not exact: allow 0.1 bp.
    assert history.curve_on(date(2025, 2, 1))(5.0) == pytest.approx(FEB(5.0), abs=1e-5)


def test_date_with_too_few_points_names_the_date():
    points = pd.DataFrame({"date": pd.Timestamp("2025-01-01"), "tenor_years": [1, 5], "zero_rate": [0.06, 0.07]})
    with pytest.raises(ValueError, match="2025-01-01"):
        fit_curve_history(points)


def test_missing_column_raises():
    with pytest.raises(ValueError, match="zero_rate"):
        fit_curve_history(pd.DataFrame({"date": [], "tenor_years": []}))


def test_fitted_curve_plugs_into_zspread_pricing():
    # End to end: a curve from the history works directly with the Phase 1 pricing.
    curve = HISTORY.curve_on(date(2025, 2, 15))
    bond = Bond(date(2023, 6, 1), date(2030, 6, 1), coupon_rate=0.085, frequency=1)
    price = dirty_price_from_zspread(bond, date(2025, 2, 15), curve, 0.015)
    assert zspread_from_dirty_price(bond, date(2025, 2, 15), curve, price) == pytest.approx(0.015, abs=1e-9)
