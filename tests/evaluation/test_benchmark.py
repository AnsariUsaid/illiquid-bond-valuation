"""The benchmark runs and reports every stage and every bond-maths speed."""

from illiquid.data.simulator import SimulationConfig, simulate_market, write_market
from illiquid.engine import STAGES
from illiquid.evaluation.benchmark import run_benchmark, write_benchmark


def test_benchmark_reports_every_stage(tmp_path):
    write_market(simulate_market(SimulationConfig(seed=31, n_issuers=10, n_bonds=30, n_days=70)), tmp_path)
    report = run_benchmark(tmp_path, calls=50)
    assert set(STAGES) <= set(report["pipeline_seconds"])
    assert all(rate > 0 for rate in report["bond_maths_per_second"].values())
    assert write_benchmark(report, tmp_path / "bench.json").exists()
