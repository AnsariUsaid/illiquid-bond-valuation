"""A small web API for the Stillwater UI.

Start it with `illiquid serve` (or `make ui`). Routes:

    GET  /api/overview                 page 1: headline numbers, data check, every bond
    GET  /api/bonds/{bond_id}          page 2: one bond in detail
    GET  /api/honesty                  page 3: is the range honest?
    POST /api/runs                     page 4: start a run on the sample or on uploaded files
    GET  /api/runs/{run_id}            page 4: live progress of that run
    GET  /api/download/valuations.csv  current valuations
    GET  /api/download/metrics.json    current scorecard
    GET  /api/sample/{file}            the sample input files, to use as templates

The engine does all the work; this file only moves results between it and the browser.
A finished run replaces the current results, so every page shows the newest data.
"""

import hashlib
import json
import os
import pickle
import threading
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from illiquid.engine import STAGES, round_numbers, run_pipeline
from illiquid.web import views

SAMPLE_DIR = Path("data/sample")
WORK_DIR = Path("out/web")
UI_DIST = Path("ui/dist")
INPUT_FILES = ["bonds.csv", "trades.csv", "riskfree_curve.csv"]


class Store:
    """The results every page reads from, swapped in one go when a run finishes."""

    def __init__(self):
        self.lock = threading.Lock()
        self.result = None
        self.history = None
        self.dataset = "sample"

    def set(self, result, dataset: str) -> None:
        history = views.trade_history(result)  # slow-ish: do it before taking the lock
        with self.lock:
            self.result, self.history, self.dataset = result, history, dataset

    def get(self):
        with self.lock:
            return self.result, self.history, self.dataset


STORE = Store()
JOBS: dict[str, dict] = {}
JOBS_LOCK = threading.Lock()  # guards JOBS: two uploads arriving together must not both start


CODE_DIR = Path(__file__).resolve().parents[1]  # the illiquid package


def _fingerprint(folder: Path) -> str:
    """A hash of the input files AND the engine code.

    Cached results are reused only when both are identical. Hashing the data alone was a
    bug: after an engine fix, the cache kept serving results from the old code.
    """
    digest = hashlib.sha256()
    for name in INPUT_FILES + ["truth.csv"]:
        path = folder / name
        if path.exists():
            digest.update(path.read_bytes())
    for source in sorted(CODE_DIR.rglob("*.py")):
        digest.update(source.read_bytes())
    return digest.hexdigest()[:16]


def load_sample() -> None:
    """Load results for the sample data: from the on-disk cache if the data is unchanged."""
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    cache = WORK_DIR / f"sample-{_fingerprint(SAMPLE_DIR)}.pkl"
    if cache.exists():
        result = pickle.loads(cache.read_bytes())  # our own file, written below
    else:
        result = run_pipeline(SAMPLE_DIR)
        # Write to a temporary file, then rename: a crash mid-write must never leave a
        # half-written cache that breaks every later start. (A rename is all-or-nothing.)
        partial = cache.with_suffix(".tmp")
        partial.write_bytes(pickle.dumps(result))
        os.replace(partial, cache)
    STORE.set(result, "sample")


def _current():
    result, history, dataset = STORE.get()
    if result is None:
        load_sample()
        result, history, dataset = STORE.get()
    return result, history, dataset


app = FastAPI(title="Stillwater API")


@app.get("/api/overview")
def get_overview():
    result, _, dataset = _current()
    return views.overview(result, dataset)


@app.get("/api/bonds/{bond_id}")
def get_bond(bond_id: str):
    result, history, _ = _current()
    try:
        return views.bond_detail(result, bond_id, history)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"bond {bond_id} was not valued") from None


@app.get("/api/honesty")
def get_honesty():
    result, _, dataset = _current()
    return views.honesty(result, dataset)


# --- Runs -----------------------------------------------------------------

def _progress(stage: int, replay_fraction: float) -> float:
    """Overall progress: the history replay is ~80% of the time, the other stages share the rest."""
    if stage < 3:
        return 0.04 * stage
    if stage == 3:
        return 0.12 + 0.80 * replay_fraction
    return 0.94


def _run_job(job: dict, folder: Path, as_of: str | None, dataset: str) -> None:
    def on_stage(i, _name):
        with JOBS_LOCK:
            job.update(stage=i, progress=_progress(i, 0.0))

    def on_progress(fraction):
        with JOBS_LOCK:
            job["progress"] = _progress(3, fraction)

    try:
        result = run_pipeline(folder, as_of, on_stage=on_stage, on_progress=on_progress)
        STORE.set(result, dataset)
        with JOBS_LOCK:
            job.update(
                phase="done", progress=1.0, stage=len(STAGES),
                bonds_valued=result.metrics["run"]["bonds_valued"],
                problems=[{"file": p.file, "line": p.line, "reason": p.reason} for p in result.market.problems[:50]],
                problem_count=len(result.market.problems),
            )
    except Exception as error:  # report any failure to the page instead of crashing the server
        with JOBS_LOCK:
            job.update(phase="error", error=str(error))


@app.post("/api/runs")
async def start_run(
    source: str = Form("sample"),
    as_of: str = Form(""),
    bonds: Annotated[UploadFile | None, File()] = None,
    trades: Annotated[UploadFile | None, File()] = None,
    riskfree_curve: Annotated[UploadFile | None, File()] = None,
):
    if source not in ("sample", "upload"):
        raise HTTPException(status_code=400, detail="source must be 'sample' or 'upload'")
    if source == "upload":
        missing = [name for name, f in [("bonds.csv", bonds), ("trades.csv", trades),
                                        ("riskfree_curve.csv", riskfree_curve)] if f is None]
        if missing:
            raise HTTPException(status_code=400, detail=f"missing file(s): {', '.join(missing)}")

    # Reserve the job slot BEFORE reading the uploads (reading waits on the network, and a
    # second upload could slip in during that wait if we checked first and reserved later).
    run_id = uuid.uuid4().hex[:12]
    job = {"id": run_id, "phase": "running", "stage": 0, "stages": STAGES, "progress": 0.0,
           "dataset": "yours" if source == "upload" else "sample", "error": None}
    with JOBS_LOCK:
        if any(j["phase"] == "running" for j in JOBS.values()):
            raise HTTPException(status_code=409, detail="a run is already in progress")
        JOBS[run_id] = job

    if source == "upload":
        uploads = {"bonds.csv": bonds, "trades.csv": trades, "riskfree_curve.csv": riskfree_curve}
        folder = WORK_DIR / "uploads" / run_id
        try:
            folder.mkdir(parents=True, exist_ok=True)
            for name, f in uploads.items():
                (folder / name).write_bytes(await f.read())
        except Exception as error:
            with JOBS_LOCK:
                job.update(phase="error", error=f"could not save the upload: {error}")
            raise HTTPException(status_code=400, detail=job["error"]) from None
    else:
        folder = SAMPLE_DIR

    threading.Thread(target=_run_job, args=(job, folder, as_of or None, job["dataset"]), daemon=True).start()
    return get_run(run_id)


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    with JOBS_LOCK:  # a copy, taken under the lock: the run's thread keeps changing the original
        if run_id not in JOBS:
            raise HTTPException(status_code=404, detail="no such run")
        return dict(JOBS[run_id])


@app.get("/api/download/valuations.csv")
def download_valuations():
    result, _, _ = _current()
    text = round_numbers(result.valuations).to_csv(index=False, date_format="%Y-%m-%d")
    return Response(text, media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=valuations.csv"})


@app.get("/api/download/metrics.json")
def download_metrics():
    result, _, _ = _current()
    return Response(json.dumps(result.metrics, indent=2, allow_nan=False), media_type="application/json",
                    headers={"Content-Disposition": "attachment; filename=metrics.json"})


@app.get("/api/sample/{name}")
def download_sample(name: str):
    # Only the three input files, by exact name: nothing else on disk can be reached.
    if name not in INPUT_FILES:
        raise HTTPException(status_code=404, detail="unknown sample file")
    return FileResponse(SAMPLE_DIR / name, media_type="text/csv", filename=name)


# The built React UI, if present, is served from the same address.
if UI_DIST.exists():
    app.mount("/", StaticFiles(directory=UI_DIST, html=True), name="ui")
