"""The web API end to end: pages, downloads, and a real upload run in the background."""

import time

import pytest
from fastapi.testclient import TestClient

from illiquid.web import app as web_app


@pytest.fixture()
def client(web_result):
    web_app.STORE.set(web_result, "sample")
    web_app.JOBS.clear()
    return TestClient(web_app.app)


def test_pages_respond(client, web_result):
    assert client.get("/api/overview").status_code == 200
    assert client.get("/api/honesty").status_code == 200
    bond_id = web_result.valuations["bond_id"].iloc[0]
    assert client.get(f"/api/bonds/{bond_id}").json()["id"] == bond_id


def test_unknown_bond_is_404(client):
    assert client.get("/api/bonds/NOPE").status_code == 404


def test_downloads(client):
    csv = client.get("/api/download/valuations.csv")
    assert csv.status_code == 200 and csv.text.startswith("bond_id,")
    assert "vs_trades" in client.get("/api/download/metrics.json").json()


def test_upload_missing_file_is_rejected(client, web_data_dir):
    files = {"bonds": ("bonds.csv", (web_data_dir / "bonds.csv").read_bytes())}
    response = client.post("/api/runs", data={"source": "upload"}, files=files)
    assert response.status_code == 400


def test_upload_run_finishes_and_replaces_results(client, web_data_dir, tmp_path, monkeypatch):
    monkeypatch.setattr(web_app, "WORK_DIR", tmp_path)
    files = {key: (f"{key}.csv", (web_data_dir / f"{key}.csv").read_bytes())
             for key in ["bonds", "trades", "riskfree_curve"]}
    job = client.post("/api/runs", data={"source": "upload"}, files=files).json()
    assert job["phase"] == "running"

    deadline = time.time() + 120
    while time.time() < deadline:
        job = client.get(f"/api/runs/{job['id']}").json()
        if job["phase"] != "running":
            break
        time.sleep(0.5)
    assert job["phase"] == "done", job.get("error")
    assert job["progress"] == 1.0 and job["bonds_valued"] > 0
    assert client.get("/api/overview").json()["dataset"] == "yours"


def test_cache_key_changes_when_engine_code_changes(tmp_path, monkeypatch, web_data_dir):
    before = web_app._fingerprint(web_data_dir)
    code = tmp_path / "illiquid"
    code.mkdir()
    (code / "engine.py").write_text("# a different engine")
    monkeypatch.setattr(web_app, "CODE_DIR", code)
    assert web_app._fingerprint(web_data_dir) != before


def test_sample_files_download_and_nothing_else(client):
    assert client.get("/api/sample/bonds.csv").text.startswith("bond_id,")
    assert client.get("/api/sample/truth.csv").status_code == 404
    assert client.get("/api/sample/..%2Fpyproject.toml").status_code == 404


def test_bad_upload_reports_the_engine_error_and_keeps_old_results(client, web_data_dir, tmp_path, monkeypatch):
    monkeypatch.setattr(web_app, "WORK_DIR", tmp_path)
    bad_bonds = (web_data_dir / "bonds.csv").read_text().replace("coupon_rate", "coupon")  # required column missing
    files = {
        "bonds": ("bonds.csv", bad_bonds.encode()),
        "trades": ("trades.csv", (web_data_dir / "trades.csv").read_bytes()),
        "riskfree_curve": ("riskfree_curve.csv", (web_data_dir / "riskfree_curve.csv").read_bytes()),
    }
    job = client.post("/api/runs", data={"source": "upload"}, files=files).json()
    deadline = time.time() + 30
    while job["phase"] == "running" and time.time() < deadline:
        time.sleep(0.2)
        job = client.get(f"/api/runs/{job['id']}").json()
    assert job["phase"] == "error"
    assert "coupon_rate" in job["error"]
    assert client.get("/api/overview").json()["dataset"] == "sample"  # nothing was replaced


def test_every_page_works_when_no_range_is_calibrated_yet(tmp_path):
    # A tiny upload with too little history: every coverage number is "no data" (null).
    # This used to return 500 on /api/overview and /api/honesty and lock the UI.
    from illiquid.data.simulator import SimulationConfig, simulate_market, write_market
    from illiquid.engine import run_pipeline

    write_market(simulate_market(SimulationConfig(seed=1, n_issuers=8, n_bonds=20, n_days=25)), tmp_path)
    result = run_pipeline(tmp_path)
    web_app.STORE.set(result, "upload")
    client = TestClient(web_app.app)
    overview = client.get("/api/overview")
    assert overview.status_code == 200
    assert overview.json()["coverage_90"]["actual"] is None
    assert client.get("/api/honesty").status_code == 200
    assert client.get("/api/download/metrics.json").status_code == 200
    bond_id = result.valuations["bond_id"].iloc[0]
    assert client.get(f"/api/bonds/{bond_id}").status_code == 200


def test_a_second_run_is_refused_while_one_is_running(client):
    # The slot is checked and reserved under one lock, so two runs can never both start.
    with web_app.JOBS_LOCK:
        web_app.JOBS["busy"] = {"id": "busy", "phase": "running"}
    assert client.post("/api/runs", data={"source": "sample"}).status_code == 409
    snapshot = web_app.get_run("busy")
    snapshot["phase"] = "changed"  # get_run hands out a copy, never the live job another thread edits
    assert web_app.JOBS["busy"]["phase"] == "running"
