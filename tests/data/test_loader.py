"""File checker: good files load; big problems stop; bad rows are dropped with a reason."""

from datetime import date
from pathlib import Path

import pytest

from illiquid.data import DataError, bonds_by_id, load_market

GOOD_BONDS = """bond_id,issuer_id,issue_date,maturity_date,coupon_rate,frequency,day_count,rating,sector,seniority,issue_size
B1,I1,2022-03-15,2029-03-15,0.0875,1,ACT/ACT-ICMA,AA,NBFC,senior_secured,500
B2,I2,2023-01-10,2028-01-10,0.0790,2,ACT/365F,AAA,PSU,senior_unsecured,1200
"""

GOOD_TRADES = """trade_date,bond_id,clean_price,quantity
2025-04-02,B1,99.42,25
2025-04-03,B2,100.10,10
"""

GOOD_CURVE = """date,tenor_years,zero_rate
2025-04-01,0.25,0.064
2025-04-01,1,0.066
2025-04-01,5,0.069
2025-04-01,10,0.071
"""


def write_files(folder: Path, bonds=GOOD_BONDS, trades=GOOD_TRADES, curve=GOOD_CURVE) -> Path:
    (folder / "bonds.csv").write_text(bonds)
    (folder / "trades.csv").write_text(trades)
    (folder / "riskfree_curve.csv").write_text(curve)
    return folder


def reasons(market) -> list[str]:
    return [p.reason for p in market.problems]


# --- Good input -----------------------------------------------------------


def test_good_files_load_without_problems(tmp_path):
    market = load_market(write_files(tmp_path))
    assert len(market.bonds) == 2 and len(market.trades) == 2 and len(market.curve_points) == 4
    assert market.problems == []
    assert "No problems" in market.problem_summary()


def test_rows_become_bond_objects(tmp_path):
    bonds = bonds_by_id(load_market(write_files(tmp_path)).bonds)
    assert bonds["B1"].maturity_date == date(2029, 3, 15)
    assert bonds["B2"].frequency == 2


def test_extra_columns_and_spaces_are_ignored(tmp_path):
    bonds = GOOD_BONDS.replace("issue_size\n", "issue_size,notes\n").replace(",500\n", ",500,hello\n")
    bonds = bonds.replace(",1200\n", ",1200,\n").replace("B1,I1", " B1 , I1 ")
    market = load_market(write_files(tmp_path, bonds=bonds))
    assert list(market.bonds["bond_id"]) == ["B1", "B2"]


# --- Big problems stop everything -------------------------------------------


def test_missing_file_raises(tmp_path):
    write_files(tmp_path)
    (tmp_path / "trades.csv").unlink()
    with pytest.raises(DataError, match="trades.csv"):
        load_market(tmp_path)


def test_missing_column_raises(tmp_path):
    with pytest.raises(DataError, match="clean_price"):
        load_market(write_files(tmp_path, trades="trade_date,bond_id,quantity\n"))


def test_no_valid_bonds_raises(tmp_path):
    only_bad = GOOD_BONDS.splitlines()[0] + "\nB1,I1,2029-01-01,2022-01-01,0.08,1,ACT/ACT-ICMA,AA,NBFC,senior_secured,500\n"
    with pytest.raises(DataError, match="no valid bonds"):
        load_market(write_files(tmp_path, bonds=only_bad, trades="trade_date,bond_id,clean_price,quantity\n"))


# --- Bad rows are dropped and reported ---------------------------------------


@pytest.mark.parametrize(
    "bad_row, expected_reason",
    [
        ("B3,I3,2022-13-45,2029-03-15,0.08,1,ACT/ACT-ICMA,AA,NBFC,senior_secured,500", "not YYYY-MM-DD"),
        ("B3,I3,2029-03-15,2022-03-15,0.08,1,ACT/ACT-ICMA,AA,NBFC,senior_secured,500", "not after issue_date"),
        ("B3,I3,2022-03-15,2029-03-15,8.5,1,ACT/ACT-ICMA,AA,NBFC,senior_secured,500", "looks like a percent"),
        ("B3,I3,2022-03-15,2029-03-15,0.08,3,ACT/ACT-ICMA,AA,NBFC,senior_secured,500", "frequency"),
        ("B3,I3,2022-03-15,2029-03-15,0.08,1,ACT/999,AA,NBFC,senior_secured,500", "day_count"),
        ("B3,I3,2022-03-15,2029-03-15,0.08,1,ACT/ACT-ICMA,ZZ,NBFC,senior_secured,500", "rating"),
        ("B3,I3,2022-03-15,2029-03-15,0.08,1,ACT/ACT-ICMA,AA,NBFC,junior,500", "seniority"),
        ("B3,I3,2022-03-15,2029-03-15,0.08,1,ACT/ACT-ICMA,AA,NBFC,senior_secured,-5", "issue_size"),
        ("B1,I9,2022-03-15,2029-03-15,0.08,1,ACT/ACT-ICMA,AA,NBFC,senior_secured,500", "duplicate bond_id"),
    ],
)
def test_bad_bond_row_is_dropped(tmp_path, bad_row, expected_reason):
    market = load_market(write_files(tmp_path, bonds=GOOD_BONDS + bad_row + "\n"))
    assert len(market.bonds) == 2  # the two good bonds survive
    assert len(market.problems) == 1
    assert expected_reason in market.problems[0].reason
    assert market.problems[0].line == 4  # header is line 1, good bonds are lines 2-3


@pytest.mark.parametrize(
    "bad_row, expected_reason",
    [
        ("2025-04-05,B1,-3,10", "clean_price"),
        ("2025-04-05,B1,99.5,0", "quantity"),
        ("2025-04-05,B9,99.5,10", "not found"),
        ("2021-01-01,B1,99.5,10", "outside the bond's life"),
        ("05/04/2025,B1,99.5,10", "not YYYY-MM-DD"),
    ],
)
def test_bad_trade_row_is_dropped(tmp_path, bad_row, expected_reason):
    market = load_market(write_files(tmp_path, trades=GOOD_TRADES + bad_row + "\n"))
    assert len(market.trades) == 2
    assert len(market.problems) == 1 and expected_reason in market.problems[0].reason


def test_curve_percent_typo_and_thin_dates_are_dropped(tmp_path):
    curve = GOOD_CURVE + "2025-04-01,30,7.2\n" + "2025-04-02,1,0.066\n2025-04-02,5,0.069\n"
    market = load_market(write_files(tmp_path, curve=curve))
    assert len(market.curve_points) == 4
    assert any("not a decimal" in r for r in reasons(market))
    assert sum("fewer than 3 curve points" in r for r in reasons(market)) == 2


def test_trades_of_dropped_bonds_are_also_dropped(tmp_path):
    bonds = GOOD_BONDS.replace("0.0875", "8.75")  # B1 becomes invalid
    market = load_market(write_files(tmp_path, bonds=bonds))
    assert list(market.bonds["bond_id"]) == ["B2"]
    assert list(market.trades["bond_id"]) == ["B2"]
    assert "Dropped 2 invalid row(s)" in market.problem_summary()
