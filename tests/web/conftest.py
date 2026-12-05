"""Shared fixtures for the web tests: one small practice market run through the real engine."""

import pytest

pytest.importorskip("fastapi")  # web tests need the optional 'web' dependency group

from illiquid.data.simulator import SimulationConfig, simulate_market, write_market  # noqa: E402
from illiquid.engine import run_pipeline  # noqa: E402
from illiquid.web import views  # noqa: E402


@pytest.fixture(scope="session")
def web_data_dir(tmp_path_factory):
    folder = tmp_path_factory.mktemp("web_market")
    write_market(simulate_market(SimulationConfig(seed=9, n_issuers=25, n_bonds=70, n_days=90)), folder)
    return folder


@pytest.fixture(scope="session")
def web_result(web_data_dir):
    return run_pipeline(web_data_dir)


@pytest.fixture(scope="session")
def web_history(web_result):
    return views.trade_history(web_result)
