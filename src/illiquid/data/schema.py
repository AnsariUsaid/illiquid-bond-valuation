"""The input format: three CSV files and the rules their columns must follow.

bonds.csv            one row per bond (its term sheet)
trades.csv           one row per trade that actually happened
riskfree_curve.csv   government zero rates: one row per maturity per date

Dates are written YYYY-MM-DD. Rates and coupons are decimals (0.085 = 8.5%).
Prices are clean prices per 100 of face value.
"""

BOND_COLUMNS = [
    "bond_id",        # unique id, e.g. B0001
    "issuer_id",      # the company that issued it
    "issue_date",
    "maturity_date",
    "coupon_rate",    # annual, decimal
    "frequency",      # coupons per year: 1, 2, 4 or 12
    "day_count",      # ACT/ACT-ICMA, 30/360 or ACT/365F
    "rating",         # see RATING_SCALE
    "sector",         # free text, e.g. NBFC, Bank, Infrastructure
    "seniority",      # see SENIORITIES
    "issue_size",     # amount issued (any consistent unit, e.g. INR crore); bigger usually trades more
]

TRADE_COLUMNS = [
    "trade_date",
    "bond_id",
    "clean_price",    # per 100 face
    "quantity",       # face value traded (any consistent unit)
]

CURVE_COLUMNS = [
    "date",
    "tenor_years",    # maturity in years
    "zero_rate",      # continuously compounded zero rate, decimal (NOT a coupon-bond yield)
]

# Safest first. Indian agencies (CRISIL, ICRA, CARE, ...) use this scale.
RATING_SCALE = [
    "AAA", "AA+", "AA", "AA-", "A+", "A", "A-",
    "BBB+", "BBB", "BBB-", "BB+", "BB", "BB-", "B+", "B", "B-", "C", "D",
]

# The model only values investment-grade bonds (BBB- and better). Below that, prices depend
# on default and recovery, which a spread model trained on investment-grade trades cannot know.
INVESTMENT_GRADE = RATING_SCALE[:RATING_SCALE.index("BBB-") + 1]

SENIORITIES = ["senior_secured", "senior_unsecured", "subordinated"]

DATE_FORMAT = "%Y-%m-%d"
