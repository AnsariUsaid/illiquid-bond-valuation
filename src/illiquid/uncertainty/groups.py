"""Staleness groups, for calibrating each kind of bond separately.

Why: plain conformal calibration only promises the AVERAGE coverage. Our own check found
that the average hid a real problem: bonds whose last trade was long ago were covered
far less often than promised (83% instead of 90%), and fresh bonds more often (92%).

The fix is "group-conditional" (Mondrian) conformal: keep one calibrator per group, so
each group's own past mistakes set that group's range width, and each group gets its own
coverage guarantee. Groups are based on days since the bond's last trade.
"""

import math

# (group name, largest "days since last trade" in that group). Never traded = the last group.
GROUPS = [
    ("traded within 7 days", 7),
    ("8-30 days", 30),
    ("31-90 days", 90),
    ("over 90 days", math.inf),
]
GROUP_NAMES = [name for name, _ in GROUPS]


def staleness_group(days_since_trade) -> str:
    """The group of a bond whose last trade was `days_since_trade` days ago.

    A bond that has never traded (missing value) is put with the stalest bonds.
    """
    if days_since_trade is None or (isinstance(days_since_trade, float) and math.isnan(days_since_trade)):
        return GROUPS[-1][0]
    for name, largest in GROUPS:
        if days_since_trade <= largest:
            return name
    return GROUPS[-1][0]
