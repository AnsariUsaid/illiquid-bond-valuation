"""End to end: files in -> scorecard and valuations out, through the real CLI."""

import json

import pandas as pd
import pytest

from illiquid.cli import main
from illiquid.data.simulator import SimulationConfig, simulate_market, write_market
from illiquid.engine import parse_as_of, run_pipeline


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


def test_trades_after_the_last_curve_date_still_count(data_dir, tmp_path):
    # The curve file stops a week before the trades do. Those last trades used to be cut off
    # because the valuation date was based on the curve alone.
    curve = pd.read_csv(data_dir / "riskfree_curve.csv", parse_dates=["date"])
    last_week = curve["date"] >= curve["date"].max() - pd.Timedelta(days=7)
    for name in ["bonds.csv", "trades.csv"]:
        (tmp_path / name).write_text((data_dir / name).read_text())
    curve[~last_week].to_csv(tmp_path / "riskfree_curve.csv", index=False, date_format="%Y-%m-%d")
    result = run_pipeline(tmp_path)
    all_trades = pd.read_csv(data_dir / "trades.csv", parse_dates=["trade_date"])
    assert pd.Timestamp(result.metrics["run"]["value_date"]) > all_trades["trade_date"].max()
    assert result.spread_trades["trade_date"].max() == all_trades["trade_date"].max()


def test_weekend_as_of_rolls_to_monday():
    assert str(parse_as_of("2025-06-28").date()) == "2025-06-30"  # Saturday -> Monday
    assert str(parse_as_of("2025-06-30").date()) == "2025-06-30"


@pytest.mark.parametrize("argv, message", [
    (["check", "/no/such/folder"], "missing input file"),
    (["run", "--as-of", "30/06/2025"], "YYYY-MM-DD"),
])
def test_cli_input_errors_are_one_line_not_a_traceback(argv, message, capsys):
    with pytest.raises(SystemExit) as stop:
        main(argv)
    assert stop.value.code == 2
    error = capsys.readouterr().err
    assert error.startswith("Input error:") and message in error and "Traceback" not in error
