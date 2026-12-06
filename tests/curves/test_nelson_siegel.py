"""Nelson-Siegel fitting: recovers known curves, handles limits and bad input."""

import math

import numpy as np
import pytest

from illiquid.curves.nelson_siegel import (
    TAU_GRID,
    NelsonSiegelCurve,
    annual_to_continuous,
    fit_nelson_siegel,
)

# Typical published maturities, in years.
TENORS = [0.25, 0.5, 1, 2, 3, 5, 7, 10, 15, 30]


def test_recovers_exact_parameters_when_tau_is_on_grid():
    true = NelsonSiegelCurve(beta0=0.072, beta1=-0.012, beta2=0.008, tau=float(TAU_GRID[120]))
    fitted = fit_nelson_siegel(TENORS, true(np.array(TENORS)))
    assert fitted.tau == true.tau
    assert fitted.beta0 == pytest.approx(true.beta0, abs=1e-10)
    assert fitted.beta1 == pytest.approx(true.beta1, abs=1e-10)
    assert fitted.beta2 == pytest.approx(true.beta2, abs=1e-10)
    assert fitted.fit_rmse < 1e-12


def test_recovers_curve_shape_when_tau_is_off_grid():
    true = NelsonSiegelCurve(beta0=0.07, beta1=-0.02, beta2=0.015, tau=2.345)
    fitted = fit_nelson_siegel(TENORS, true(np.array(TENORS)))
    grid = np.linspace(0.25, 30, 300)  # inside the published tenors (outside, the curve is flat)
    worst_gap_bps = np.max(np.abs(fitted(grid) - true(grid))) * 10_000
    assert worst_gap_bps < 0.5


def test_flat_curve_stays_flat():
    fitted = fit_nelson_siegel(TENORS, [0.065] * len(TENORS))
    for t in [0.1, 1, 5, 20, 50]:
        assert fitted(t) == pytest.approx(0.065, abs=1e-10)


def test_short_and_long_end_limits():
    curve = NelsonSiegelCurve(beta0=0.07, beta1=-0.02, beta2=0.01, tau=2.0)
    assert curve(0.0) == pytest.approx(0.07 - 0.02)  # z(0) = b0 + b1, no division by zero
    assert curve(1_000.0) == pytest.approx(0.07, abs=1e-4)  # z(very long) -> b0


def test_noisy_points_fit_closely():
    rng = np.random.default_rng(7)
    true = NelsonSiegelCurve(beta0=0.071, beta1=-0.015, beta2=0.01, tau=1.7)
    noisy = true(np.array(TENORS)) + rng.normal(0, 0.0002, len(TENORS))  # 2 bp noise
    fitted = fit_nelson_siegel(TENORS, noisy)
    assert fitted.fit_rmse < 0.0003


def test_same_input_gives_same_curve():
    rates = [0.060, 0.062, 0.064, 0.067, 0.069, 0.071, 0.072, 0.073, 0.073, 0.074]
    assert fit_nelson_siegel(TENORS, rates) == fit_nelson_siegel(TENORS, rates)


def test_works_with_negative_rates():
    rates = [-0.005, -0.004, -0.003, -0.001, 0.0, 0.002, 0.004, 0.006, 0.008, 0.009]
    fitted = fit_nelson_siegel(TENORS, rates)
    assert fitted.fit_rmse < 0.001


def test_returns_array_for_many_tenors():
    curve = NelsonSiegelCurve(beta0=0.07, beta1=-0.02, beta2=0.01, tau=2.0)
    assert isinstance(curve(1.0), float)
    assert curve(np.array([1.0, 2.0])).shape == (2,)


@pytest.mark.parametrize(
    "tenors, rates",
    [
        ([1, 2, 3, 5], [0.06, 0.065, 0.068, 0.07]),  # too few points (4: exact fits are too easy)
        ([1, 2, 3], [0.06, float("nan"), 0.07]),  # missing value
        ([0, 2, 3], [0.06, 0.065, 0.07]),  # zero tenor
        ([1, 2, 3], [0.06, 0.07]),  # length mismatch
    ],
)
def test_bad_input_raises(tenors, rates):
    with pytest.raises(ValueError):
        fit_nelson_siegel(tenors, rates)


def test_annual_to_continuous():
    assert annual_to_continuous(0.07) == pytest.approx(math.log(1.07))


# --- Sparse curves (found by review: a 3-point fit gave a 25% "short rate") -------------


def test_sparse_noisy_curve_stays_between_its_points():
    tenors = [1, 2, 5, 7, 10]
    rates = [0.0600, 0.0652, 0.0698, 0.0711, 0.0720]  # a little noise, as published data has
    fitted = fit_nelson_siegel(tenors, rates)
    grid = np.array([0.01, 0.1, 0.25, 0.5, 1, 3, 5, 10, 15, 30])
    assert np.all(fitted(grid) > min(rates) - 0.003) and np.all(fitted(grid) < max(rates) + 0.003)
    assert 1 <= fitted.tau <= 10  # the hump sits where there is data


def test_rates_are_flat_outside_the_published_tenors():
    fitted = fit_nelson_siegel(TENORS[2:8], [0.06, 0.064, 0.067, 0.069, 0.070, 0.071])  # 1y .. 10y
    assert fitted(0.1) == fitted(0.5) == fitted(1)
    assert fitted(15) == fitted(30) == fitted(10)
