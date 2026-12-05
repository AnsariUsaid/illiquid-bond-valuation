"""Page payloads: right shapes, numbers consistent with the engine, ranges consistent in rupees."""

import pytest

from illiquid.web import views


def test_overview_lists_every_valued_bond(web_result):
    page = views.overview(web_result, "sample")
    assert len(page["bonds"]) == page["bonds_valued"] == len(web_result.valuations)
    assert page["coverage_90"]["actual"] == web_result.metrics["vs_trades"]["ranges"]["coverage"]["90"]
    row = page["bonds"][0]
    assert row["low_90"] < row["price"] < row["high_90"]


def test_overview_accuracy_compares_on_the_same_trades(web_result):
    acc = views.overview(web_result, "sample")["accuracy"]
    assert acc["n"] > 0
    assert acc["model"] < acc["peer"]


def test_price_build_ends_at_todays_price(web_result, web_history):
    bond_id = web_result.valuations["bond_id"].iloc[0]
    page = views.bond_detail(web_result, bond_id, web_history)
    assert page["build"]["final_price"] == pytest.approx(page["price"], abs=1e-3)
    levels = {level["level"]: level for level in page["levels"]}
    assert levels["95"]["low"] <= levels["90"]["low"] <= levels["50"]["low"] < page["price"]


def test_history_inside_flag_matches_rupee_ranges(web_history):
    # The range is checked in spread terms by the backtest; in rupees it must agree,
    # because price falls whenever spread rises.
    inside_by_price = (web_history["actual_price"] >= web_history["low_90"] - 1e-9) & \
                      (web_history["actual_price"] <= web_history["high_90"] + 1e-9)
    agreement = (inside_by_price == web_history["inside_90"]).mean()
    assert agreement > 0.999


def test_unknown_bond_raises_keyerror(web_result, web_history):
    with pytest.raises(KeyError):
        views.bond_detail(web_result, "NOPE", web_history)


def test_honesty_page_has_every_section(web_result):
    page = views.honesty(web_result, "sample")
    assert [level["level"] for level in page["levels"]] == ["50", "80", "90", "95"]
    assert page["by_rating"][-1]["rating"] == "ALL"
    assert page["staleness"] and page["truth"]
    for week in page["rolling"]:
        assert 0 <= week["coverage"] <= 1
