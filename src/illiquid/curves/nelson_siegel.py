"""Risk-free zero curve fitted with the Nelson-Siegel model.

The market publishes government (risk-free) rates at only a few maturities.
Bonds mature at any time, so we fit a smooth curve through those points:

    z(t) = b0 + b1 * slope(t) + b2 * hump(t)

    slope(t) = (1 - e^(-t/tau)) / (t/tau)      starts at 1, fades to 0
    hump(t)  = slope(t) - e^(-t/tau)           starts at 0, rises, fades to 0

  b0   long-run level      (z goes to b0 for very long maturities)
  b1   slope               (z(0) = b0 + b1, the very short rate)
  b2   hump in the middle
  tau  where the hump sits (in years)

Rates are continuously compounded decimals (0.07 = 7%), matching the Z-spread
pricing in illiquid.bonds.pricing.

Guard rails (found by testing sparse curves): with only a few points, many shapes fit
them exactly and the formula can shoot off outside the points (a 25% "short rate" from
a curve that starts at 1 year). So we (1) need at least MIN_POINTS points, (2) only try
tau values between the shortest and longest tenor, and (3) never extrapolate the shape:
below the shortest tenor the rate stays at the shortest tenor's rate, above the longest
it stays at the longest one's ("flat extrapolation", a common market convention).
"""

import math
from dataclasses import dataclass

import numpy as np

# Candidate values for tau: 200 points from 0.05 to 15 years, evenly spaced on a log scale.
TAU_GRID = np.geomspace(0.05, 15.0, 200)

MIN_POINTS = 5  # three betas fit any 3 points exactly; 5 leave room to check the shape


def shape_functions(t, tau: float) -> tuple[np.ndarray, np.ndarray]:
    """The slope(t) and hump(t) shapes for a given tau (works on a number or an array)."""
    x = np.asarray(t, dtype=float) / tau
    # At t = 0 the slope formula is 0/0. Its mathematical limit is 1, so use that.
    near_zero = x < 1e-10
    x_safe = np.where(near_zero, 1.0, x)
    slope = np.where(near_zero, 1.0, (1.0 - np.exp(-x_safe)) / x_safe)
    hump = slope - np.exp(-x)
    return slope, hump


@dataclass(frozen=True)
class NelsonSiegelCurve:
    """A fitted curve. Call it like a function: curve(3.5) is the zero rate at 3.5 years."""

    beta0: float
    beta1: float
    beta2: float
    tau: float
    fit_rmse: float = 0.0  # root-mean-square fitting error on the input points (decimal)
    shortest: float = 0.0        # tenors outside [shortest, longest] get the rate at the edge
    longest: float = math.inf

    def __call__(self, t):
        t = np.clip(np.asarray(t, dtype=float), self.shortest, self.longest)  # flat extrapolation
        slope, hump = shape_functions(t, self.tau)
        rate = self.beta0 + self.beta1 * slope + self.beta2 * hump
        # Return a plain float for a single maturity, an array for many.
        return float(rate) if np.ndim(rate) == 0 else rate


def fit_nelson_siegel(tenors, rates) -> NelsonSiegelCurve:
    """Fit a Nelson-Siegel curve to (tenor in years, zero rate) points.

    Method: for each candidate tau, the model is a plain linear regression
        rate = b0 * 1 + b1 * slope(t) + b2 * hump(t)
    so ordinary least squares gives the best betas in one step. We keep the tau
    whose fit has the smallest squared error. No starting guess is needed, it
    cannot fail to converge, and the same input always gives the same curve.
    """
    tenors = np.asarray(tenors, dtype=float)
    rates = np.asarray(rates, dtype=float)

    if tenors.shape != rates.shape or tenors.ndim != 1:
        raise ValueError("tenors and rates must be 1-D lists of the same length")
    if len(tenors) < MIN_POINTS:
        raise ValueError(f"need at least {MIN_POINTS} points to fit a curve, got {len(tenors)}")
    if not (np.all(np.isfinite(tenors)) and np.all(np.isfinite(rates))):
        raise ValueError("tenors and rates must not contain NaN or infinity")
    if np.any(tenors <= 0):
        raise ValueError("tenors must be positive (in years)")

    # Only taus inside the range of the data: the hump must sit where there are points.
    taus = TAU_GRID[(TAU_GRID >= tenors.min()) & (TAU_GRID <= tenors.max())]
    if len(taus) == 0:
        taus = TAU_GRID[[np.argmin(np.abs(TAU_GRID - tenors.max()))]]

    best = None  # (squared error, tau, betas)
    for tau in taus:
        slope, hump = shape_functions(tenors, tau)
        X = np.column_stack([np.ones_like(tenors), slope, hump])
        betas, *_ = np.linalg.lstsq(X, rates, rcond=None)
        squared_error = float(np.sum((X @ betas - rates) ** 2))
        if best is None or squared_error < best[0]:
            best = (squared_error, float(tau), betas)

    squared_error, tau, betas = best
    return NelsonSiegelCurve(
        beta0=float(betas[0]),
        beta1=float(betas[1]),
        beta2=float(betas[2]),
        tau=tau,
        fit_rmse=math.sqrt(squared_error / len(tenors)),
        shortest=float(tenors.min()),
        longest=float(tenors.max()),
    )


def annual_to_continuous(rate: float) -> float:
    """Convert an annually compounded rate to a continuously compounded one: ln(1 + r)."""
    return math.log1p(rate)
