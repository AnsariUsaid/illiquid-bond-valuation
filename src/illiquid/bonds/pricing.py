"""Bond pricing: cash flows, accrued interest, price <-> yield and price <-> Z-spread.

Key terms
---------
settle date   The day the buyer pays and receives the bond.
dirty price   What the buyer actually pays: the present value of all future cash flows.
accrued       Interest earned since the last coupon that the buyer must hand to the seller,
              because the buyer will receive the whole next coupon.
clean price   dirty price - accrued. Markets quote clean prices, because a clean price does
              not jump on every coupon date.
yield (YTM)   The single discount rate that makes the present value of the cash flows
              equal the dirty price.
Z-spread      A constant extra rate added on top of the risk-free zero curve so that the
              discounted cash flows equal the dirty price. It measures credit risk.

All prices are per 100 of face value. All rates are decimals (0.07 = 7%).
"""

from collections.abc import Callable
from datetime import date

import numpy as np
from scipy.optimize import brentq

from illiquid.bonds.bond import Bond
from illiquid.bonds.daycount import ACT_ACT_ICMA, THIRTY_360, actual_days, year_fraction
from illiquid.bonds.schedule import coupon_schedule

# Search range for solving yields and spreads: -50% to +500%.
# Price always falls as the rate rises, so a single answer exists inside this range
# for any sensible price.
LOWEST_RATE = -0.5
HIGHEST_RATE = 5.0


def _check_settle(bond: Bond, settle: date) -> None:
    if settle < bond.issue_date:
        raise ValueError("settle date is before the issue date")
    if settle >= bond.maturity_date:
        raise ValueError("settle date is on or after maturity; nothing is left to price")


def coupon_period(bond: Bond, settle: date) -> tuple[date, date]:
    """The regular coupon period that contains `settle`, as (start, end).

    For a settle date inside a short first period, `start` is the notional regular
    date before the issue date (accrual itself still starts at the issue date).
    """
    _check_settle(bond, settle)
    dates = coupon_schedule(bond.issue_date, bond.maturity_date, bond.frequency)
    for start, end in zip(dates, dates[1:], strict=False):  # consecutive pairs
        if start <= settle < end:
            return start, end
    raise AssertionError("unreachable: settle was checked to be before maturity")


# Day counts whose full regular coupons are always exactly coupon / frequency. Using the day
# count for them too gave 30/360 month-end bonds alternating coupons (3.9556 / 4.0667, not 4.0).
FIXED_COUPON_DAY_COUNTS = (ACT_ACT_ICMA, THIRTY_360)


def _coupon_amount(bond: Bond, period_start: date, period_end: date) -> float:
    """Coupon paid at the end of one period, per 100 face.

    A full regular period pays exactly 100 x coupon / frequency (ACT/ACT-ICMA and 30/360).
    The day count is used only where a period is not full: interest accrues from the issue
    date, so a short first period pays less. ACT/365F coupons follow actual days, as that
    convention does (182/365 one half-year, 183/365 the next).
    """
    if period_start >= bond.issue_date and bond.day_count in FIXED_COUPON_DAY_COUNTS:
        return 100.0 * bond.coupon_rate / bond.frequency
    accrual_start = max(period_start, bond.issue_date)
    fraction = year_fraction(
        accrual_start, period_end, bond.day_count,
        period_start=period_start, period_end=period_end, frequency=bond.frequency,
    )
    return 100.0 * bond.coupon_rate * fraction


def cash_flows(bond: Bond, settle: date) -> list[tuple[date, float]]:
    """Every payment the buyer will receive after `settle`, as (date, amount per 100 face).

    A coupon paid exactly on the settle date belongs to the seller, so it is excluded.
    The final payment includes the 100 of principal.
    """
    _check_settle(bond, settle)
    dates = coupon_schedule(bond.issue_date, bond.maturity_date, bond.frequency)
    flows = []
    for start, end in zip(dates, dates[1:], strict=False):  # consecutive pairs
        if end <= settle:
            continue
        amount = _coupon_amount(bond, start, end)
        if end == bond.maturity_date:
            amount += 100.0
        flows.append((end, amount))
    return flows


def accrued_interest(bond: Bond, settle: date) -> float:
    """Interest built up since the last coupon (or since issue), per 100 face."""
    period_start, period_end = coupon_period(bond, settle)
    accrual_start = max(period_start, bond.issue_date)
    fraction = year_fraction(
        accrual_start, settle, bond.day_count,
        period_start=period_start, period_end=period_end, frequency=bond.frequency,
    )
    return 100.0 * bond.coupon_rate * fraction


# ---------------------------------------------------------------------------
# Yield to maturity (market "street" convention)
# ---------------------------------------------------------------------------

def dirty_price_from_yield(bond: Bond, settle: date, ytm: float) -> float:
    """Present value of the cash flows at yield `ytm`, compounded `frequency` times a year.

        price = sum of  CF_i / (1 + ytm/f) ** (w + i)

    w is the fraction of the current coupon period still left before the next payment,
    and i = 0, 1, 2, ... counts payments. Payments are exactly one period apart, which
    is why their exponents go up by 1.
    """
    f = bond.frequency
    if 1 + ytm / f <= 0:
        raise ValueError("yield is too negative for this compounding frequency")

    period_start, next_coupon = coupon_period(bond, settle)
    w = actual_days(settle, next_coupon) / actual_days(period_start, next_coupon)

    price = 0.0
    for i, (_, amount) in enumerate(cash_flows(bond, settle)):
        price += amount / (1 + ytm / f) ** (w + i)
    return price


def clean_price_from_yield(bond: Bond, settle: date, ytm: float) -> float:
    """Quoted (clean) price at yield `ytm`."""
    return dirty_price_from_yield(bond, settle, ytm) - accrued_interest(bond, settle)


def yield_from_clean_price(bond: Bond, settle: date, clean_price: float) -> float:
    """The yield that reproduces a quoted clean price.

    There is no formula for this, so we search for it. Price falls steadily as yield
    rises, so exactly one yield matches. Brent's method (scipy `brentq`) finds it:
    it is bisection (guaranteed to converge) sped up with smarter steps when safe.
    """
    target_dirty = clean_price + accrued_interest(bond, settle)

    def gap(ytm: float) -> float:
        return dirty_price_from_yield(bond, settle, ytm) - target_dirty

    if gap(LOWEST_RATE) < 0 or gap(HIGHEST_RATE) > 0:
        raise ValueError(f"no yield between {LOWEST_RATE:.0%} and {HIGHEST_RATE:.0%} gives this price")
    return brentq(gap, LOWEST_RATE, HIGHEST_RATE, xtol=1e-14)


# ---------------------------------------------------------------------------
# Z-spread over a risk-free zero curve
# ---------------------------------------------------------------------------

ZeroCurve = Callable[[float], float]
"""A function: time in years -> continuously compounded risk-free zero rate."""


def _risk_free_values(bond: Bond, settle: date, zero_rate: ZeroCurve) -> tuple[np.ndarray, np.ndarray]:
    """Time to each payment (years) and each payment discounted at the risk-free rate only.

    Computed once, so that trying many spreads (while solving) is just
        price(spread) = sum of  risk_free_value_i * exp(-spread * t_i)
    which is the same formula as below, only faster.
    """
    flows = cash_flows(bond, settle)
    times = np.array([actual_days(settle, pay_date) / 365.0 for pay_date, _ in flows])
    amounts = np.array([amount for _, amount in flows])
    rates = np.array([zero_rate(t) for t in times])
    return times, amounts * np.exp(-rates * times)


def dirty_price_from_zspread(bond: Bond, settle: date, zero_rate: ZeroCurve, spread: float) -> float:
    """Present value when every cash flow is discounted at (risk-free zero rate + spread).

        price = sum of  CF_i * exp(-(z(t_i) + spread) * t_i)

    t_i is the time to each payment in years (actual days / 365). Continuous compounding
    matches the zero curve fitted in the curves module.
    """
    times, risk_free_values = _risk_free_values(bond, settle, zero_rate)
    return float(np.sum(risk_free_values * np.exp(-spread * times)))


def zspread_from_dirty_price(bond: Bond, settle: date, zero_rate: ZeroCurve, dirty_price: float) -> float:
    """The Z-spread that reproduces a dirty price. Solved with Brent's method, as for yield."""
    times, risk_free_values = _risk_free_values(bond, settle, zero_rate)

    def gap(spread: float) -> float:
        return float(np.sum(risk_free_values * np.exp(-spread * times))) - dirty_price

    if gap(LOWEST_RATE) < 0 or gap(HIGHEST_RATE) > 0:
        raise ValueError(f"no spread between {LOWEST_RATE:.0%} and {HIGHEST_RATE:.0%} gives this price")
    return brentq(gap, LOWEST_RATE, HIGHEST_RATE, xtol=1e-14)


def clean_prices_from_zspreads(bond: Bond, settle: date, zero_rate: ZeroCurve, spreads) -> np.ndarray:
    """Clean prices for several Z-spreads at once (same bond, same day).

    Used to price a guess and both ends of every range in one go, without
    rebuilding the cash flows for each spread.
    """
    times, risk_free_values = _risk_free_values(bond, settle, zero_rate)
    spreads = np.asarray(spreads, dtype=float)
    dirty = (risk_free_values[None, :] * np.exp(-spreads[:, None] * times[None, :])).sum(axis=1)
    return dirty - accrued_interest(bond, settle)
