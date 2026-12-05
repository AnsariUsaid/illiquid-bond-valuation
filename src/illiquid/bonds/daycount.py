"""Day-count conventions: how much of a year lies between two dates.

Bonds do not all measure time the same way. The convention decides how much
interest has built up between two dates, so it changes the price a buyer pays.

Every convention here returns a "year fraction", and accrued interest is then
always the same simple formula:  100 x coupon_rate x year_fraction.
"""

from datetime import date

ACT_ACT_ICMA = "ACT/ACT-ICMA"  # international bond standard; Indian corporate bonds use Actual/Actual
THIRTY_360 = "30/360"  # every month counts as 30 days; Indian government bonds
ACT_365F = "ACT/365F"  # actual days divided by a fixed 365

SUPPORTED_CONVENTIONS = (ACT_ACT_ICMA, THIRTY_360, ACT_365F)


def actual_days(start: date, end: date) -> int:
    """Calendar days between two dates."""
    return (end - start).days


def days_30_360(start: date, end: date) -> int:
    """Days between two dates when every month is treated as 30 days long.

    Uses the common "bond basis" rules:
      - a start on the 31st is treated as the 30th;
      - an end on the 31st is treated as the 30th, but only if the start was the 30th or 31st.
    """
    d1 = min(start.day, 30)
    d2 = end.day
    if d2 == 31 and d1 == 30:
        d2 = 30
    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)


def year_fraction(
    start: date,
    end: date,
    convention: str,
    period_start: date | None = None,
    period_end: date | None = None,
    frequency: int | None = None,
) -> float:
    """Fraction of a year between `start` and `end` under a day-count convention.

    ACT/ACT-ICMA measures time relative to the coupon period, so it also needs the
    regular coupon period (`period_start`, `period_end`) and the coupons per year
    (`frequency`):  days / (frequency x days in the coupon period).
    A full coupon period therefore always counts as exactly 1/frequency of a year.
    """
    if convention == ACT_365F:
        return actual_days(start, end) / 365.0

    if convention == THIRTY_360:
        return days_30_360(start, end) / 360.0

    if convention == ACT_ACT_ICMA:
        if period_start is None or period_end is None or frequency is None:
            raise ValueError("ACT/ACT-ICMA needs period_start, period_end and frequency")
        days_in_period = actual_days(period_start, period_end)
        return actual_days(start, end) / (frequency * days_in_period)

    raise ValueError(f"Unknown day-count convention {convention!r}; use one of {SUPPORTED_CONVENTIONS}")
