"""End to end: files in -> scorecard and valuations out, through the real CLI."""

import json

import pandas as pd
import pytest

from illiquid.cli import main
from illiquid.data.simulator import SimulationConfig, simulate_market, write_market
from illiquid.engine import run_pipeline


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory):
    folder = tmp_path_factory.mktemp("market")
    write_market(simulate_market(SimulationConfig(seed=5, n_issuers=25, n_bonds=70, n_days=90)), folder)
    return folder


def test_cli_run_writes_all_outputs(data_dir, tmp_path, capsys):
    main(["run", "--data-dir", str(data_dir), "--out", str(tmp_path)])
    printed = capsys.readouterr().out
    assert "SCORECARD vs next trades" in printed and "Done in" in printed
    valuations = pd.read_csv(tmp_path / "valuations.csv")
    metrics = json.loads((tmp_path / "metrics.json").read_text())
    assert len(valuations) == metrics["run"]["bonds_valued"] > 0
    assert (tmp_path / "predictions.csv").exists()


def test_every_valuation_sits_inside_its_ranges(data_dir):
    v = run_pipeline(data_dir).valuations
    assert (v["price_low_90"] < v["price"]).all() and (v["price"] < v["price_high_90"]).all()
    assert (v["price_low_95"] <= v["price_low_90"]).all() and (v["price_high_90"] <= v["price_high_95"]).all()
    assert v["calibrated"].any()  # tiny test data: a sparse staleness group may still be in warm-up


def test_default_value_date_uses_every_trade(data_dir):
    result = run_pipeline(data_dir)
    last_trade = pd.read_csv(data_dir / "trades.csv", parse_dates=["trade_date"])["trade_date"].max()
    assert pd.Timestamp(result.metrics["run"]["value_date"]) > last_trade


def test_as_of_ignores_later_data(data_dir):
    result = run_pipeline(data_dir, as_of="2024-04-15")
    assert result.metrics["run"]["value_date"] == "2024-04-15"
    assert (result.backtest.trade_log["date"] < "2024-04-15").all()


def test_runs_without_an_answer_key(data_dir, tmp_path):
    for name in ["bonds.csv", "trades.csv", "riskfree_curve.csv"]:
        (tmp_path / name).write_text((data_dir / name).read_text())
    assert "vs_truth" not in run_pipeline(tmp_path).metrics
