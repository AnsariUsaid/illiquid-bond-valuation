"""Day-count conventions checked against hand-worked examples."""

from datetime import date

import pytest

from illiquid.bonds.daycount import (
    ACT_365F,
    ACT_ACT_ICMA,
    THIRTY_360,
    days_30_360,
    year_fraction,
)


def test_act_365f_counts_leap_day():
    # 2024 is a leap year: 366 actual days, divided by a fixed 365.
    assert year_fraction(date(2024, 1, 1), date(2025, 1, 1), ACT_365F) == pytest.approx(366 / 365)


def test_30_360_month_end_rules():
    # Start on the 31st becomes 30; end on the 31st becomes 30 because start was 30.
    assert days_30_360(date(2024, 1, 31), date(2024, 3, 31)) == 60
    # End on the 31st stays 31 when the start day is below 30.
    assert days_30_360(date(2024, 2, 28), date(2024, 8, 31)) == 183


def test_30_360_full_half_year_is_exactly_half():
    assert year_fraction(date(2024, 3, 15), date(2024, 9, 15), THIRTY_360) == 0.5


def test_icma_full_period_is_one_over_frequency():
    yf = year_fraction(
        date(2024, 1, 15), date(2024, 7, 15), ACT_ACT_ICMA,
        period_start=date(2024, 1, 15), period_end=date(2024, 7, 15), frequency=2,
    )
    assert yf == pytest.approx(0.5)


def test_icma_without_period_raises():
    with pytest.raises(ValueError):
        year_fraction(date(2024, 1, 1), date(2024, 6, 1), ACT_ACT_ICMA)


def test_unknown_convention_raises():
    with pytest.raises(ValueError):
        year_fraction(date(2024, 1, 1), date(2024, 6, 1), "ACT/999")
