"""Coupon schedules: regular dates, month ends, short first periods."""

from datetime import date

import pytest

from illiquid.bonds.schedule import add_months, coupon_schedule


def test_add_months_clamps_to_month_end():
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert add_months(date(2025, 8, 31), -6) == date(2025, 2, 28)
    assert add_months(date(2024, 11, 15), 3) == date(2025, 2, 15)


def test_regular_semiannual_schedule():
    dates = coupon_schedule(date(2020, 6, 15), date(2025, 6, 15), frequency=2)
    assert dates[0] == date(2020, 6, 15)  # period start, equals issue
    assert len(dates[1:]) == 10  # 5 years x 2 payments
    assert dates[-1] == date(2025, 6, 15)


def test_month_end_dates_do_not_drift():
    dates = coupon_schedule(date(2024, 8, 31), date(2026, 8, 31), frequency=2)
    assert dates[1:] == [date(2025, 2, 28), date(2025, 8, 31), date(2026, 2, 28), date(2026, 8, 31)]


def test_february_month_end_maturity_pays_on_month_ends():
    # Matures 29 Feb: without the end-of-month rule, coupons fell on 29 Aug, not 31 Aug.
    dates = coupon_schedule(date(2024, 2, 29), date(2026, 2, 28), frequency=2)
    assert dates[1:] == [date(2024, 8, 31), date(2025, 2, 28), date(2025, 8, 31), date(2026, 2, 28)]


def test_short_first_period_starts_before_issue():
    dates = coupon_schedule(date(2024, 3, 1), date(2027, 6, 15), frequency=1)
    assert dates[0] == date(2023, 6, 15)  # notional start, before issue
    assert dates[1] == date(2024, 6, 15)  # first (short) coupon


def test_bad_frequency_raises():
    with pytest.raises(ValueError):
        coupon_schedule(date(2024, 1, 1), date(2030, 1, 1), frequency=3)
