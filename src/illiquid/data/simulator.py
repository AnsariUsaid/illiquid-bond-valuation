"""Practice-market generator: realistic fake data, because no real data is provided.

What it makes (in the same three-file format as real input, plus an answer key):
  - companies (issuers) with a rating and a sector
  - bonds issued by those companies
  - a government zero curve for every business day that drifts slowly
  - a hidden TRUE credit spread for every bond on every day
  - rare, random trades whose prices are the true price plus noise
  - an answer key with the true price, used ONLY to check the model later

How a bond's true spread is built (in basis points, 100 bps = 1%):

    spread = rating level             riskier rating -> higher spread
           + sector extra             e.g. real estate pays more than PSUs
           + seniority extra          unsecured / subordinated pay more
           + company extra            fixed per company, plus a slow random walk
           + bond extra               small fixed amount per bond
           + small-issue extra        small issues are harder to sell
           + maturity extra           longer remaining life -> slightly higher
           + market mood x risk       one shared random walk; riskier bonds move more

All randomness comes from one seed, so the same seed always gives the same market.
"""

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from illiquid.bonds import Bond, accrued_interest, dirty_price_from_zspread
from illiquid.curves.nelson_siegel import NelsonSiegelCurve

# --- The "rules" of the fake market (rough Indian corporate bond levels) ------

RATING_LEVEL_BPS = {
    "AAA": 60, "AA+": 85, "AA": 110, "AA-": 140, "A+": 180,
    "A": 225, "A-": 275, "BBB+": 340, "BBB": 410, "BBB-": 490,
}
RATING_WEIGHTS = [0.20, 0.12, 0.15, 0.12, 0.10, 0.10, 0.07, 0.06, 0.05, 0.03]  # Indian market is mostly AAA/AA

SECTOR_EXTRA_BPS = {
    "PSU": -20, "Bank": -10, "Utilities": -5, "Manufacturing": 5,
    "Infrastructure": 15, "NBFC": 40, "Real Estate": 70,
}
SENIORITY_EXTRA_BPS = {"senior_secured": 0, "senior_unsecured": 35, "subordinated": 90}
SENIORITY_WEIGHTS = [0.6, 0.3, 0.1]

MATURITY_EXTRA_BPS_PER_YEAR = 6
MIN_SPREAD_BPS = 5

CURVE_TENORS = [0.25, 0.5, 1, 2, 3, 5, 7, 10, 15, 30]


@dataclass(frozen=True)
class SimulationConfig:
    """Knobs for the practice market. Defaults give the shipped sample data."""

    seed: int = 42
    n_issuers: int = 100
    n_bonds: int = 400
    start: date = date(2024, 1, 1)
    n_days: int = 390                    # business days (~18 months)
    truth_every_n_days: int = 5          # answer-key rows every 5th business day
    # Optional sudden market-wide spread jump, for stress tests.
    shock_day: int | None = None         # index of the business day the shock hits
    shock_bps: float = 0.0


@dataclass
class SimulatedMarket:
    bonds: pd.DataFrame
    trades: pd.DataFrame
    curve_points: pd.DataFrame
    truth: pd.DataFrame  # answer key: NEVER give this to the model


def _random_walk(rng: np.random.Generator, n_steps: int, step_size: float) -> np.ndarray:
    """A value that starts at 0 and moves by a small random step each day."""
    return np.cumsum(rng.normal(0.0, step_size, n_steps))


def _make_issuers(cfg: SimulationConfig, rng: np.random.Generator) -> pd.DataFrame:
    return pd.DataFrame({
        "issuer_id": [f"ISS{i:03d}" for i in range(1, cfg.n_issuers + 1)],
        "rating": rng.choice(list(RATING_LEVEL_BPS), size=cfg.n_issuers, p=RATING_WEIGHTS),
        "sector": rng.choice(list(SECTOR_EXTRA_BPS), size=cfg.n_issuers),
        "company_extra_bps": rng.normal(0, 25, cfg.n_issuers),
    })


def _make_bonds(cfg: SimulationConfig, issuers: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    for k in range(1, cfg.n_bonds + 1):
        issuer = issuers.iloc[rng.integers(len(issuers))]
        tenor_years = int(rng.choice([3, 5, 7, 10, 15]))
        # Issued up to 5 years before the start, but must still be alive 6 months in.
        while True:
            issue = pd.Timestamp(cfg.start) - pd.Timedelta(days=int(rng.integers(0, 5 * 365)))
            maturity = issue + pd.DateOffset(years=tenor_years)
            if maturity > pd.Timestamp(cfg.start) + pd.Timedelta(days=180):
                break
        # Coupon is roughly what the bond needed to pay when issued: ~7% + its spread.
        rough_spread = RATING_LEVEL_BPS[issuer["rating"]] + SECTOR_EXTRA_BPS[issuer["sector"]]
        coupon = 0.068 + rough_spread / 10_000 + rng.normal(0, 0.003)
        rows.append({
            "bond_id": f"B{k:04d}",
            "issuer_id": issuer["issuer_id"],
            "issue_date": issue,
            "maturity_date": maturity,
            "coupon_rate": round(max(coupon, 0.0) * 400) / 400,  # nearest 0.25%
            "frequency": int(rng.choice([1, 2, 4], p=[0.7, 0.2, 0.1])),
            "day_count": str(rng.choice(["ACT/ACT-ICMA", "ACT/365F"], p=[0.85, 0.15])),
            "rating": issuer["rating"],
            "sector": issuer["sector"],
            "seniority": str(rng.choice(list(SENIORITY_EXTRA_BPS), p=SENIORITY_WEIGHTS)),
            "issue_size": round(float(rng.lognormal(np.log(300), 0.8)), 1),
        })
    return pd.DataFrame(rows)


def _make_curves(cfg: SimulationConfig, rng: np.random.Generator) -> list[NelsonSiegelCurve]:
    """One true Nelson-Siegel curve per day. Each beta drifts but is pulled back to normal."""
    long_run = np.array([0.072, -0.008, 0.006])  # level, slope, hump
    daily_noise = np.array([0.0003, 0.0004, 0.0004])
    pull_back = 0.02
    betas = long_run.copy()
    curves = []
    for _ in range(cfg.n_days):
        betas = betas + pull_back * (long_run - betas) + rng.normal(0, daily_noise)
        curves.append(NelsonSiegelCurve(float(betas[0]), float(betas[1]), float(betas[2]), tau=1.8))
    return curves


def _true_clean_price(bond: Bond, day: date, curve: NelsonSiegelCurve, spread_bps: float) -> float:
    return dirty_price_from_zspread(bond, day, curve, spread_bps / 10_000) - accrued_interest(bond, day)


def simulate_market(cfg: SimulationConfig = SimulationConfig()) -> SimulatedMarket:
    """Build a complete practice market. Same config (and seed) -> identical output."""
    rng = np.random.default_rng(cfg.seed)
    days = pd.bdate_range(cfg.start, periods=cfg.n_days)

    issuers = _make_issuers(cfg, rng)
    bonds = _make_bonds(cfg, issuers, rng)
    curves = _make_curves(cfg, rng)

    # --- Pieces of the true spread that move over time -----------------------
    market_mood = _random_walk(rng, cfg.n_days, step_size=2.0)  # bps
    if cfg.shock_day is not None:
        market_mood[cfg.shock_day:] += cfg.shock_bps
    company_walk = {iid: _random_walk(rng, cfg.n_days, step_size=1.0) for iid in issuers["issuer_id"]}

    # --- Pieces that are fixed per bond ---------------------------------------
    company_extra = issuers.set_index("issuer_id")["company_extra_bps"]
    fixed_bps = (
        bonds["rating"].map(RATING_LEVEL_BPS)
        + bonds["sector"].map(SECTOR_EXTRA_BPS)
        + bonds["seniority"].map(SENIORITY_EXTRA_BPS)
        + bonds["issuer_id"].map(company_extra)
        + rng.normal(0, 10, len(bonds))                       # bond extra
        + 25 * np.exp(-bonds["issue_size"] / 300)              # small-issue extra
    ).to_numpy()
    risk_multiplier = (bonds["rating"].map(RATING_LEVEL_BPS) / 200).to_numpy()

    def true_spread_bps(b: int, d: int) -> float:
        years_left = (bonds.at[b, "maturity_date"] - days[d]).days / 365
        spread = (
            fixed_bps[b]
            + MATURITY_EXTRA_BPS_PER_YEAR * years_left
            + company_walk[bonds.at[b, "issuer_id"]][d]
            + risk_multiplier[b] * market_mood[d]
        )
        return max(spread, MIN_SPREAD_BPS)

    bond_objects = [
        Bond(r.issue_date.date(), r.maturity_date.date(), r.coupon_rate, r.frequency, r.day_count)
        for r in bonds.itertuples()
    ]

    def is_alive(b: int, d: int) -> bool:
        return bonds.at[b, "issue_date"] <= days[d] < bonds.at[b, "maturity_date"]

    # --- Trades: rare and random ------------------------------------------------
    # Each bond gets its own trading rate. Most trade rarely; big issues a bit more.
    # Median is about one trade every 30 business days; some bonds almost never trade.
    daily_rate = np.exp(rng.normal(np.log(0.03), 1.0, len(bonds))) * np.sqrt(bonds["issue_size"] / 300)
    daily_rate = np.minimum(daily_rate.to_numpy(), 0.5)
    trades_happen = rng.random((len(bonds), cfg.n_days)) < daily_rate[:, None]

    trade_rows = []
    for b, d in zip(*np.nonzero(trades_happen), strict=True):
        if not is_alive(b, d):
            continue
        quantity = max(1, round(float(rng.lognormal(np.log(10), 1.0))))
        # Price noise, expressed as extra spread. Small trades are noisier.
        # Student-t noise has fat tails: mostly small, occasionally a big outlier.
        noise_bps = (6 + 20 / np.sqrt(quantity)) * rng.standard_t(df=4)
        observed_spread = true_spread_bps(b, d) + noise_bps
        price = _true_clean_price(bond_objects[b], days[d].date(), curves[d], observed_spread)
        trade_rows.append({
            "trade_date": days[d], "bond_id": bonds.at[b, "bond_id"],
            "clean_price": round(price, 4), "quantity": quantity,
        })
    trades = pd.DataFrame(trade_rows, columns=["trade_date", "bond_id", "clean_price", "quantity"])
    trades = trades.sort_values(["trade_date", "bond_id"], kind="stable").reset_index(drop=True)

    # --- Published government curve: true curve plus tiny rounding noise -------
    curve_rows = []
    for d, day in enumerate(days):
        for tenor in CURVE_TENORS:
            rate = curves[d](tenor) + rng.normal(0, 0.00003)  # ~0.3 bp
            curve_rows.append({"date": day, "tenor_years": tenor, "zero_rate": round(rate, 6)})
    curve_points = pd.DataFrame(curve_rows)

    # --- Answer key: true spread and price every few days ------------------------
    truth_rows = []
    for d in range(0, cfg.n_days, cfg.truth_every_n_days):
        for b in range(len(bonds)):
            if not is_alive(b, d):
                continue
            spread = true_spread_bps(b, d)
            truth_rows.append({
                "date": days[d], "bond_id": bonds.at[b, "bond_id"],
                "true_spread_bps": round(spread, 3),
                "true_clean_price": round(_true_clean_price(bond_objects[b], days[d].date(), curves[d], spread), 6),
            })
    truth = pd.DataFrame(truth_rows)

    return SimulatedMarket(bonds=bonds, trades=trades, curve_points=curve_points, truth=truth)


def write_market(market: SimulatedMarket, out_dir) -> None:
    """Save the market as CSV files: the three input files plus truth.csv (the answer key)."""
    from pathlib import Path

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    fmt = "%Y-%m-%d"
    market.bonds.to_csv(out / "bonds.csv", index=False, date_format=fmt)
    market.trades.to_csv(out / "trades.csv", index=False, date_format=fmt)
    market.curve_points.to_csv(out / "riskfree_curve.csv", index=False, date_format=fmt)
    market.truth.to_csv(out / "truth.csv", index=False, date_format=fmt)
