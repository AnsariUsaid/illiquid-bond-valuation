"""The Bond: the fixed facts from a bond's term sheet."""

from dataclasses import dataclass
from datetime import date

from illiquid.bonds.daycount import ACT_ACT_ICMA, SUPPORTED_CONVENTIONS
from illiquid.bonds.schedule import ALLOWED_FREQUENCIES


@dataclass(frozen=True)
class Bond:
    """Term-sheet details of a fixed-coupon bond.

    All prices in this project are per 100 of face value.

    coupon_rate: annual coupon as a decimal (0.085 means 8.5% a year). 0 means a zero-coupon bond.
    frequency:   coupons per year (1 = annual, 2 = semi-annual, 4 = quarterly, 12 = monthly).
    day_count:   convention used to measure accrued interest (see daycount.py).
    """

    issue_date: date
    maturity_date: date
    coupon_rate: float
    frequency: int = 1
    day_count: str = ACT_ACT_ICMA

    def __post_init__(self) -> None:
        if self.maturity_date <= self.issue_date:
            raise ValueError("maturity_date must be after issue_date")
        if self.coupon_rate < 0:
            raise ValueError("coupon_rate cannot be negative")
        if self.frequency not in ALLOWED_FREQUENCIES:
            raise ValueError(f"frequency must be one of {ALLOWED_FREQUENCIES}")
        if self.day_count not in SUPPORTED_CONVENTIONS:
            raise ValueError(f"day_count must be one of {SUPPORTED_CONVENTIONS}")
