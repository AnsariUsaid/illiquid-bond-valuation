"""Read the three input files and check them.

Two kinds of problems:
  - A big problem (file missing, a required column missing) stops everything with a
    clear DataError, because nothing sensible can be done.
  - A problem in a single row (bad date, negative price, unknown bond, ...) drops only
    that row and records why in `MarketData.problems`. One bad row should not stop a
    run, but bad data must never be hidden either.
"""

import csv
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from illiquid.bonds import Bond
from illiquid.bonds.daycount import SUPPORTED_CONVENTIONS
from illiquid.bonds.schedule import ALLOWED_FREQUENCIES
from illiquid.curves.nelson_siegel import MIN_POINTS
from illiquid.data.schema import (
    BOND_COLUMNS,
    CURVE_COLUMNS,
    DATE_FORMAT,
    INVESTMENT_GRADE,
    RATING_SCALE,
    SENIORITIES,
    TRADE_COLUMNS,
)

BONDS_FILE = "bonds.csv"
TRADES_FILE = "trades.csv"
CURVE_FILE = "riskfree_curve.csv"

TOO_MANY_DROPPED = 0.20  # warn when more than 20% of a file's rows are dropped
MIN_LONGEST_TENOR = 5.0  # years: a curve date must reach at least this far to price normal bonds


class DataError(ValueError):
    """The input cannot be used at all (missing file, missing column, nothing valid left)."""


@dataclass
class Problem:
    """One dropped row: which file, which line (as shown in a text editor), and why."""

    file: str
    line: int
    reason: str


@dataclass
class MarketData:
    """Clean, checked input data, ready for the engine."""

    bonds: pd.DataFrame
    trades: pd.DataFrame
    curve_points: pd.DataFrame
    problems: list[Problem] = field(default_factory=list)
    rows_read: dict[str, int] = field(default_factory=dict)  # data rows in each file, before checks

    def problem_summary(self) -> str:
        """Short human-readable count of dropped rows, grouped by file and reason."""
        if not self.problems:
            return "No problems found: every row was valid."
        counts = Counter((p.file, p.reason) for p in self.problems)
        lines = [f"Dropped {len(self.problems)} invalid row(s):"]
        for (file, reason), n in sorted(counts.items()):
            lines.append(f"  {file}: {n} x {reason}")
        # Losing a big share of one file is usually a format problem (e.g. dates written
        # DD/MM/YYYY), not lots of bad rows, so say so loudly.
        dropped = Counter(p.file for p in self.problems)
        for file, n in sorted(dropped.items()):
            total = self.rows_read.get(file, 0)
            if total and n / total > TOO_MANY_DROPPED:
                lines.append(f"WARNING {file}: {n} of {total} rows dropped. Check the file's format.")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _read_csv(path: Path, required_columns: list[str], problems: list[Problem]) -> pd.DataFrame:
    """Read one input file as text, row by row.

    We use Python's csv reader (not pandas) so that each row can be judged on its own:
      - blank lines are skipped, but line numbers still match what an editor shows;
      - empty values after the last column (a trailing comma) are ignored;
      - a row with MORE values than the header (e.g. "1,200" written with a comma) is
        dropped with a reason, instead of shifting columns or stopping the whole run.
    A file that cannot be read at all raises a clear DataError.
    """
    if not path.exists():
        raise DataError(f"missing input file: {path}")
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:  # utf-8-sig also accepts Excel's BOM
            reader = csv.reader(f)
            header = [c.strip() for c in next(reader, [])]
            rows, lines = [], []
            for values in reader:
                if not any(v.strip() for v in values):
                    continue  # blank line
                while len(values) > len(header) and values[-1].strip() == "":
                    values = values[:-1]  # trailing commas
                if len(values) > len(header):
                    problems.append(Problem(path.name, reader.line_num, "row has more values than the header"))
                    continue
                rows.append(values + [""] * (len(header) - len(values)))  # short rows: missing values
                lines.append(reader.line_num)
    except UnicodeDecodeError:
        raise DataError(f"{path.name} is not UTF-8 text; save it as UTF-8 CSV") from None
    except csv.Error as error:
        raise DataError(f"{path.name} could not be read as CSV: {error}") from None

    if not header:
        raise DataError(f"{path.name} is empty (no header row)")
    repeated = sorted({c for c in header if header.count(c) > 1})
    if repeated:
        raise DataError(f"{path.name} has column(s) more than once: {repeated}")
    missing = [c for c in required_columns if c not in header]
    if missing:
        raise DataError(f"{path.name} is missing required column(s): {missing}")
    df = pd.DataFrame(rows, columns=header, dtype=str)[required_columns].copy()
    df["_line"] = lines  # the line in the file, as shown in a text editor
    return df


def _drop(df: pd.DataFrame, bad: pd.Series, reason: str, file: str, problems: list[Problem]) -> pd.DataFrame:
    """Remove rows where `bad` is True and record each one as a Problem."""
    for line in df.loc[bad, "_line"]:
        problems.append(Problem(file, int(line), reason))
    return df.loc[~bad]


def _to_date(column: pd.Series) -> pd.Series:
    return pd.to_datetime(column.str.strip(), format=DATE_FORMAT, errors="coerce")


def _to_number(column: pd.Series) -> pd.Series:
    """Text to numbers. Anything unreadable, and "inf", becomes missing (NaN) so the checks drop it."""
    numbers = pd.to_numeric(column.str.strip(), errors="coerce")
    return numbers.where(np.isfinite(numbers))


# ---------------------------------------------------------------------------
# One function per file
# ---------------------------------------------------------------------------

def load_bonds(path: Path, problems: list[Problem], rows_read: dict | None = None) -> pd.DataFrame:
    file = path.name
    dropped_before = len(problems)
    df = _read_csv(path, BOND_COLUMNS, problems)
    if rows_read is not None:
        rows_read[file] = len(df) + len(problems) - dropped_before

    for col in ["bond_id", "issuer_id", "rating", "sector", "seniority", "day_count"]:
        df[col] = df[col].str.strip()
    df["issue_date"] = _to_date(df["issue_date"])
    df["maturity_date"] = _to_date(df["maturity_date"])
    df["coupon_rate"] = _to_number(df["coupon_rate"])
    df["frequency"] = _to_number(df["frequency"])
    df["issue_size"] = _to_number(df["issue_size"])

    df = _drop(df, (df["bond_id"] == "") | (df["issuer_id"] == ""), "empty bond_id or issuer_id", file, problems)
    missing_date = df["issue_date"].isna() | df["maturity_date"].isna()
    df = _drop(df, missing_date, "date is missing or not YYYY-MM-DD", file, problems)
    df = _drop(df, df["maturity_date"] <= df["issue_date"], "maturity_date is not after issue_date", file, problems)
    df = _drop(df, df["coupon_rate"].isna() | (df["coupon_rate"] < 0), "coupon_rate is missing or negative", file, problems)
    df = _drop(df, df["coupon_rate"] >= 1, "coupon_rate looks like a percent; use decimals (0.085, not 8.5)", file, problems)
    df = _drop(df, ~df["frequency"].isin(ALLOWED_FREQUENCIES), f"frequency must be one of {ALLOWED_FREQUENCIES}", file, problems)
    df = _drop(df, ~df["day_count"].isin(SUPPORTED_CONVENTIONS),
               f"day_count must be one of {SUPPORTED_CONVENTIONS}", file, problems)
    df = _drop(df, ~df["rating"].isin(RATING_SCALE), "rating is not on the AAA..D scale", file, problems)
    df = _drop(df, ~df["rating"].isin(INVESTMENT_GRADE),
               "rating below BBB- (high yield or default) is out of scope for this model", file, problems)
    df = _drop(df, ~df["seniority"].isin(SENIORITIES), f"seniority must be one of {SENIORITIES}", file, problems)
    df = _drop(df, df["sector"] == "", "sector is empty", file, problems)
    df = _drop(df, df["issue_size"].isna() | (df["issue_size"] <= 0), "issue_size is missing or not positive", file, problems)
    df = _drop(df, df["bond_id"].duplicated(keep="first"), "duplicate bond_id (first one kept)", file, problems)

    df["frequency"] = df["frequency"].astype(int)
    return df


def load_trades(path: Path, bonds: pd.DataFrame, problems: list[Problem], rows_read: dict | None = None) -> pd.DataFrame:
    file = path.name
    dropped_before = len(problems)
    df = _read_csv(path, TRADE_COLUMNS, problems)
    if rows_read is not None:
        rows_read[file] = len(df) + len(problems) - dropped_before

    df["bond_id"] = df["bond_id"].str.strip()
    df["trade_date"] = _to_date(df["trade_date"])
    df["clean_price"] = _to_number(df["clean_price"])
    df["quantity"] = _to_number(df["quantity"])

    df = _drop(df, df["trade_date"].isna(), "trade_date is missing or not YYYY-MM-DD", file, problems)
    # Prices are per 100 face; anything outside (0, 1000) is a typo, not a real trade.
    df = _drop(df, df["clean_price"].isna() | (df["clean_price"] <= 0) | (df["clean_price"] >= 1000),
               "clean_price is missing or outside (0, 1000)", file, problems)
    df = _drop(df, df["quantity"].isna() | (df["quantity"] <= 0), "quantity is missing or not positive", file, problems)
    df = _drop(df, ~df["bond_id"].isin(bonds["bond_id"]), "bond_id not found in bonds.csv", file, problems)

    life = bonds.set_index("bond_id")[["issue_date", "maturity_date"]]
    issue = df["bond_id"].map(life["issue_date"])
    maturity = df["bond_id"].map(life["maturity_date"])
    df = _drop(df, (df["trade_date"] < issue) | (df["trade_date"] >= maturity),
               "trade_date is outside the bond's life", file, problems)

    return df.sort_values(["trade_date", "bond_id"], kind="stable")


def load_curve(path: Path, problems: list[Problem], rows_read: dict | None = None) -> pd.DataFrame:
    file = path.name
    dropped_before = len(problems)
    df = _read_csv(path, CURVE_COLUMNS, problems)
    if rows_read is not None:
        rows_read[file] = len(df) + len(problems) - dropped_before

    df["date"] = _to_date(df["date"])
    df["tenor_years"] = _to_number(df["tenor_years"])
    df["zero_rate"] = _to_number(df["zero_rate"])

    df = _drop(df, df["date"].isna(), "date is missing or not YYYY-MM-DD", file, problems)
    bad_tenor = df["tenor_years"].isna() | (df["tenor_years"] <= 0)
    df = _drop(df, bad_tenor, "tenor_years is missing or not positive", file, problems)
    # Rates are decimals; |rate| >= 0.5 (50%) is almost certainly a percent typo.
    df = _drop(df, df["zero_rate"].isna() | (df["zero_rate"].abs() >= 0.5),
               "zero_rate is missing or not a decimal (0.07, not 7)", file, problems)
    duplicate = df.duplicated(["date", "tenor_years"], keep="first")
    df = _drop(df, duplicate, "duplicate date + tenor (first one kept)", file, problems)

    points_per_date = df.groupby("date")["date"].transform("size")
    df = _drop(df, points_per_date < MIN_POINTS, f"date has fewer than {MIN_POINTS} curve points", file, problems)
    longest = df.groupby("date")["tenor_years"].transform("max")
    df = _drop(df, longest < MIN_LONGEST_TENOR,
               f"date's longest tenor is under {MIN_LONGEST_TENOR:g} years (curve too short)", file, problems)

    return df.sort_values(["date", "tenor_years"], kind="stable")


# ---------------------------------------------------------------------------
# Everything together
# ---------------------------------------------------------------------------

def load_market(data_dir: str | Path) -> MarketData:
    """Load and check bonds.csv, trades.csv and riskfree_curve.csv from one folder."""
    data_dir = Path(data_dir)
    problems: list[Problem] = []
    rows_read: dict[str, int] = {}

    bonds = load_bonds(data_dir / BONDS_FILE, problems, rows_read)
    if bonds.empty:  # check now: trades cannot be checked without bonds
        raise DataError("no valid bonds left after checking bonds.csv")
    trades = load_trades(data_dir / TRADES_FILE, bonds, problems, rows_read)
    if trades.empty:
        raise DataError(f"no valid trades left after checking trades.csv ({_top_reason(problems, TRADES_FILE)})")
    curve_points = load_curve(data_dir / CURVE_FILE, problems, rows_read)

    if curve_points.empty:
        raise DataError("no valid risk-free curve left after checking riskfree_curve.csv "
                        f"({_top_reason(problems, CURVE_FILE)})")

    return MarketData(
        bonds=bonds.drop(columns="_line").reset_index(drop=True),
        trades=trades.drop(columns="_line").reset_index(drop=True),
        curve_points=curve_points.drop(columns="_line").reset_index(drop=True),
        problems=problems,
        rows_read=rows_read,
    )


def _top_reason(problems: list[Problem], file: str) -> str:
    """The most common reason rows of `file` were dropped, as a hint for the error message."""
    reasons = Counter(p.reason for p in problems if p.file == file)
    return f"most common problem: {reasons.most_common(1)[0][0]}" if reasons else "the file has no data rows"


def bond_from_row(row) -> Bond:
    """Turn one row of the bonds table into a Bond (the pricing object from Phase 1)."""
    return Bond(
        issue_date=row["issue_date"].date(),
        maturity_date=row["maturity_date"].date(),
        coupon_rate=float(row["coupon_rate"]),
        frequency=int(row["frequency"]),
        day_count=row["day_count"],
    )


def bonds_by_id(bonds: pd.DataFrame) -> dict[str, Bond]:
    """All bonds as {bond_id: Bond}."""
    return {row["bond_id"]: bond_from_row(row) for _, row in bonds.iterrows()}
