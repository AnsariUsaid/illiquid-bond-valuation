"""Benchmark: how long each stage takes, and how fast the bond maths is.

Run with `make bench` (or `illiquid bench`). Results go to out/benchmark.json, together with
the machine and library versions, because timings mean nothing without them.
"""

import json
import os
import platform
import time
from pathlib import Path

import numpy as np
import pandas as pd
import scipy
import sklearn

from illiquid.bonds import (
    clean_price_from_yield,
    clean_prices_from_zspreads,
    yield_from_clean_price,
    zspread_from_dirty_price,
)
from illiquid.bonds.pricing import accrued_interest
from illiquid.data.loader import bonds_by_id
from illiquid.engine import STAGES, run_pipeline


def _per_second(function, calls: int) -> float:
    start = time.perf_counter()
    for i in range(calls):
        function(i)
    return calls / (time.perf_counter() - start)


def run_benchmark(data_dir: str | Path = "data/sample", calls: int = 2000) -> dict:
    # 1) The whole pipeline, stage by stage.
    marks = []
    started = time.perf_counter()
    result = run_pipeline(data_dir, on_stage=lambda i, name: marks.append((name, time.perf_counter())))
    finished = time.perf_counter()
    stage_seconds = {}
    for k, (name, at) in enumerate(marks):
        until = marks[k + 1][1] if k + 1 < len(marks) else finished
        stage_seconds[name] = round(until - at, 2)

    # 2) Bond maths speed, on the sample's own bonds, each settled half-way through its life.
    bonds = list(bonds_by_id(result.market.bonds).values())
    settles = [b.issue_date + (b.maturity_date - b.issue_date) / 2 for b in bonds]
    curve = result.curves.curve_on(result.curves.dates[-1])
    prices = [clean_price_from_yield(b, s, 0.08) for b, s in zip(bonds, settles, strict=True)]
    n = len(bonds)

    def price(i):
        clean_price_from_yield(bonds[i % n], settles[i % n], 0.08)

    def solve_yield(i):
        yield_from_clean_price(bonds[i % n], settles[i % n], prices[i % n])

    def solve_spread(i):
        b, s = bonds[i % n], settles[i % n]
        zspread_from_dirty_price(b, s, curve, prices[i % n] + accrued_interest(b, s))

    def price_nine_spreads(i):
        clean_prices_from_zspreads(bonds[i % n], settles[i % n], curve, np.linspace(0.005, 0.04, 9))

    run = result.metrics["run"]
    return {
        "environment": {
            "machine": platform.platform(), "processor": platform.machine(), "cpu_count": os.cpu_count(),
            "python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__,
            "scipy": scipy.__version__, "scikit_learn": sklearn.__version__,
        },
        "data": {"data_dir": str(data_dir), "bonds_valued": run["bonds_valued"], "trades": run["trades_used"],
                 "replayed_trades": result.metrics["vs_trades"]["ranges"]["n"]},
        "pipeline_seconds": {"total": round(finished - started, 2), **{s: stage_seconds.get(s) for s in STAGES}},
        "bond_maths_per_second": {
            "price_from_yield": round(_per_second(price, calls)),
            "yield_from_price (solve)": round(_per_second(solve_yield, calls)),
            "zspread_from_price (solve)": round(_per_second(solve_spread, calls)),
            "price at 9 spreads (one call)": round(_per_second(price_nine_spreads, calls)),
        },
    }


def write_benchmark(report: dict, path: str | Path = "out/benchmark.json") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2))
    return path
