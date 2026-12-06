"""Coupon schedule: the dates on which a bond pays interest.

Dates are counted backwards from maturity in steps of 12/frequency months,
which is the market convention. If the bond was issued between two regular
dates, its first coupon period is shorter than the rest (a "short stub").
"""

import calendar
from datetime import date

ALLOWED_FREQUENCIES = (1, 2, 4, 12)  # annual, semi-annual, quarterly, monthly


def add_months(d: date, months: int) -> date:
    """Move a date by a whole number of months (negative goes back).

    If the target month is shorter, the day is clamped to its last day,
    e.g. 31 Aug minus 6 months -> 28 Feb (or 29 Feb in a leap year).
    """
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(d.day, last_day))


def coupon_schedule(issue_date: date, maturity_date: date, frequency: int) -> list[date]:
    """Regular coupon dates, oldest first.

    The first element is the last regular date on or before the issue date. It is
    not a payment; it marks where the first coupon period starts on paper, which is
    needed to measure a short first period correctly. Every later element is a real
    payment date, and the last one is the maturity date.

    Each date is computed directly from the maturity date (maturity minus k periods)
    instead of stepping from the previous date. Stepping would let month-end dates
    drift: 31 Aug -> 28 Feb -> 28 Aug. Computing from maturity keeps 31 Aug.

    End-of-month rule: if the bond matures on the last day of a month, every coupon is
    paid on the last day of its month. Without it, a bond maturing on 29 Feb would pay
    on 29 Aug instead of 31 Aug.
    """
    if frequency not in ALLOWED_FREQUENCIES:
        raise ValueError(f"frequency must be one of {ALLOWED_FREQUENCIES}, got {frequency}")
    if maturity_date <= issue_date:
        raise ValueError("maturity_date must be after issue_date")

    months_per_period = 12 // frequency
    month_end = maturity_date.day == calendar.monthrange(maturity_date.year, maturity_date.month)[1]
    dates = []
    k = 0
    while True:
        d = add_months(maturity_date, -k * months_per_period)
        if month_end:
            d = d.replace(day=calendar.monthrange(d.year, d.month)[1])
        dates.append(d)
        if d <= issue_date:
            break
        k += 1
    dates.reverse()
    return dates
