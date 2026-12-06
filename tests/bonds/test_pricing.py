"""Pricing: known textbook values, market identities and round-trip invariants."""

import math
from datetime import date, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from illiquid.bonds import (
    Bond,
    accrued_interest,
    cash_flows,
    clean_price_from_yield,
    dirty_price_from_yield,
    dirty_price_from_zspread,
    yield_from_clean_price,
    zspread_from_dirty_price,
)
from illiquid.bonds.daycount import ACT_365F, ACT_ACT_ICMA, THIRTY_360

# --- Known values --------------------------------------------------------


def test_textbook_annual_bond():
    # 10-year, 5% annual coupon, valued at a 6% yield on a coupon date.
    # Hand calculation: 5 x (1 - 1.06^-10) / 0.06 + 100 x 1.06^-10 = 92.6399
    bond = Bond(date(2020, 1, 1), date(2030, 1, 1), coupon_rate=0.05, frequency=1)
    assert clean_price_from_yield(bond, date(2020, 1, 1), 0.06) == pytest.approx(92.639913, abs=1e-6)


def test_zero_coupon_bond_has_closed_form():
    bond = Bond(date(2020, 1, 1), date(2030, 1, 1), coupon_rate=0.0, frequency=1)
    assert clean_price_from_yield(bond, date(2020, 1, 1), 0.07) == pytest.approx(100 / 1.07**10)


@pytest.mark.parametrize("day_count", [ACT_ACT_ICMA, THIRTY_360])
def test_par_bond_prices_at_100_on_coupon_date(day_count):
    # If the yield equals the coupon rate, the bond is worth exactly its face value.
    bond = Bond(date(2021, 3, 15), date(2031, 3, 15), coupon_rate=0.08, frequency=2, day_count=day_count)
    assert clean_price_from_yield(bond, date(2024, 9, 15), 0.08) == pytest.approx(100.0, abs=1e-10)


@pytest.mark.parametrize("day_count", [ACT_ACT_ICMA, THIRTY_360])
def test_month_end_bond_pays_equal_regular_coupons(day_count):
    # 31 Aug / 28 Feb under 30/360 used to pay 3.9556 and 4.0667 instead of 4.0 each time.
    bond = Bond(date(2024, 8, 31), date(2028, 8, 31), coupon_rate=0.08, frequency=2, day_count=day_count)
    amounts = [amount for _, amount in cash_flows(bond, date(2024, 9, 2))]
    assert amounts[:-1] == pytest.approx([4.0] * (len(amounts) - 1))
    assert amounts[-1] == pytest.approx(104.0)


def test_act_365f_coupons_follow_actual_days():
    # ACT/365F really does pay by days: 181/365 for Sep-Mar, 184/365 for Mar-Sep.
    bond = Bond(date(2024, 9, 15), date(2026, 9, 15), coupon_rate=0.08, frequency=2, day_count=ACT_365F)
    amounts = [amount for _, amount in cash_flows(bond, date(2024, 9, 16))]
    assert amounts[0] == pytest.approx(8 * 181 / 365)


# --- Accrued interest ----------------------------------------------------


def test_accrued_is_zero_on_coupon_date():
    bond = Bond(date(2021, 3, 15), date(2031, 3, 15), coupon_rate=0.08, frequency=2)
    assert accrued_interest(bond, date(2024, 9, 15)) == 0.0


def test_accrued_halfway_through_period_icma():
    # Period 15 Jan -> 15 Jul 2024 has 182 days; 91 days in is exactly half a 3% coupon.
    bond = Bond(date(2023, 1, 15), date(2028, 1, 15), coupon_rate=0.06, frequency=2)
    assert accrued_interest(bond, date(2024, 1, 15) + timedelta(days=91)) == pytest.approx(1.5)


def test_short_first_coupon_is_reduced():
    # Issued 1 Mar 2024, first regular period 15 Jun 2023 -> 15 Jun 2024 (ACT/365F).
    bond = Bond(date(2024, 3, 1), date(2027, 6, 15), coupon_rate=0.10, frequency=1, day_count=ACT_365F)
    first_date, first_amount = cash_flows(bond, date(2024, 3, 1))[0]
    assert first_date == date(2024, 6, 15)
    assert first_amount == pytest.approx(100 * 0.10 * 106 / 365)  # only 106 days of interest


def test_coupon_on_settle_date_goes_to_seller():
    bond = Bond(date(2021, 3, 15), date(2031, 3, 15), coupon_rate=0.08, frequency=2)
    first_date, _ = cash_flows(bond, date(2024, 9, 15))[0]
    assert first_date == date(2025, 3, 15)


# --- Z-spread ------------------------------------------------------------


def test_zero_coupon_zspread_closed_form():
    bond = Bond(date(2020, 1, 1), date(2025, 1, 1), coupon_rate=0.0, frequency=1)
    flat_curve = lambda t: 0.06  # noqa: E731
    t = (date(2025, 1, 1) - date(2020, 1, 1)).days / 365.0
    price = dirty_price_from_zspread(bond, date(2020, 1, 1), flat_curve, 0.02)
    assert price == pytest.approx(100 * math.exp(-0.08 * t))


def test_wider_spread_means_lower_price():
    bond = Bond(date(2022, 5, 10), date(2032, 5, 10), coupon_rate=0.09, frequency=1)
    curve = lambda t: 0.065 + 0.002 * t  # noqa: E731
    p_tight = dirty_price_from_zspread(bond, date(2024, 1, 1), curve, 0.01)
    p_wide = dirty_price_from_zspread(bond, date(2024, 1, 1), curve, 0.03)
    assert p_wide < p_tight


# --- Error handling ------------------------------------------------------


def test_settle_outside_bond_life_raises():
    bond = Bond(date(2022, 1, 1), date(2027, 1, 1), coupon_rate=0.07)
    with pytest.raises(ValueError):
        accrued_interest(bond, date(2021, 12, 31))
    with pytest.raises(ValueError):
        clean_price_from_yield(bond, date(2027, 1, 1), 0.07)


def test_invalid_bond_raises():
    with pytest.raises(ValueError):
        Bond(date(2027, 1, 1), date(2022, 1, 1), coupon_rate=0.07)
    with pytest.raises(ValueError):
        Bond(date(2022, 1, 1), date(2027, 1, 1), coupon_rate=0.07, frequency=3)
    with pytest.raises(ValueError):
        Bond(date(2022, 1, 1), date(2027, 1, 1), coupon_rate=-0.01)


def test_impossible_price_raises():
    bond = Bond(date(2022, 1, 1), date(2027, 1, 1), coupon_rate=0.07)
    with pytest.raises(ValueError):
        yield_from_clean_price(bond, date(2024, 1, 1), clean_price=10_000.0)


# --- Invariants on random bonds (property-based tests) -------------------

random_bonds = st.builds(
    lambda issue_offset, years, coupon, freq, dc: Bond(
        issue_date=date(2015, 1, 1) + timedelta(days=issue_offset),
        maturity_date=date(2015, 1, 1) + timedelta(days=issue_offset + int(years * 365.25)),
        coupon_rate=coupon,
        frequency=freq,
        day_count=dc,
    ),
    issue_offset=st.integers(0, 3650),
    years=st.floats(1.0, 30.0),
    coupon=st.floats(0.0, 0.15),
    freq=st.sampled_from([1, 2, 4, 12]),
    dc=st.sampled_from([ACT_ACT_ICMA, THIRTY_360, ACT_365F]),
)


def _settle_inside(bond: Bond, fraction: float) -> date:
    life = (bond.maturity_date - bond.issue_date).days
    return bond.issue_date + timedelta(days=int(fraction * (life - 1)))


@settings(max_examples=300, deadline=None)
@given(bond=random_bonds, where=st.floats(0.0, 1.0), ytm=st.floats(-0.02, 0.25))
def test_yield_price_round_trip(bond, where, ytm):
    settle = _settle_inside(bond, where)
    price = clean_price_from_yield(bond, settle, ytm)
    assert yield_from_clean_price(bond, settle, price) == pytest.approx(ytm, abs=1e-9)


@settings(max_examples=300, deadline=None)
@given(bond=random_bonds, where=st.floats(0.0, 1.0), y1=st.floats(-0.02, 0.25), bump=st.floats(0.0001, 0.05))
def test_higher_yield_means_lower_price(bond, where, y1, bump):
    settle = _settle_inside(bond, where)
    assert dirty_price_from_yield(bond, settle, y1 + bump) < dirty_price_from_yield(bond, settle, y1)


@settings(max_examples=200, deadline=None)
@given(bond=random_bonds, where=st.floats(0.0, 1.0), spread=st.floats(-0.01, 0.10))
def test_zspread_price_round_trip(bond, where, spread):
    settle = _settle_inside(bond, where)
    curve = lambda t: 0.06 + 0.01 * (1 - math.exp(-t / 3))  # noqa: E731  upward sloping
    price = dirty_price_from_zspread(bond, settle, curve, spread)
    assert zspread_from_dirty_price(bond, settle, curve, price) == pytest.approx(spread, abs=1e-9)


@settings(max_examples=300, deadline=None)
@given(bond=random_bonds, where=st.floats(0.0, 1.0))
def test_accrued_stays_within_one_coupon(bond, where):
    settle = _settle_inside(bond, where)
    full_coupon = 100 * bond.coupon_rate / bond.frequency
    # Small tolerance: ACT/365F and 30/360 periods are not exactly 1/frequency of a year.
    assert 0.0 <= accrued_interest(bond, settle) <= full_coupon * 1.02 + 1e-12
