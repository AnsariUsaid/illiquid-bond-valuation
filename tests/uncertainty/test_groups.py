"""Staleness groups: every bond lands in exactly one group, never-traded bonds with the stalest."""

import math

import pytest

from illiquid.uncertainty.groups import (
    GROUP_NAMES,
    LOW_RATING_GROUP,
    STALENESS_NAMES,
    range_group,
    staleness_group,
)


@pytest.mark.parametrize(
    "days, expected",
    [(0, "traded within 7 days"), (7, "traded within 7 days"), (8, "8-30 days"), (30, "8-30 days"),
     (31, "31-90 days"), (90, "31-90 days"), (91, "over 90 days"), (4000, "over 90 days"),
     (math.nan, "over 90 days"), (None, "over 90 days")],
)
def test_group_edges(days, expected):
    assert staleness_group(days) == expected


def test_groups_are_in_order_and_unique():
    assert len(STALENESS_NAMES) == len(set(STALENESS_NAMES)) == 4
    assert GROUP_NAMES == [*STALENESS_NAMES, LOW_RATING_GROUP]


def test_bbb_band_has_its_own_range_group_whatever_its_staleness():
    assert range_group(3, "BBB-") == range_group(400, "BBB+") == LOW_RATING_GROUP
    assert range_group(3, "AA") == "traded within 7 days"
