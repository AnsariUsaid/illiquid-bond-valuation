"""Command-line entry point.

    illiquid run [--data-dir DIR] [--out DIR] [--as-of YYYY-MM-DD]
                                  backtest + scorecard + today's valuations (`make run`)
    illiquid serve                start the web UI + API on http://localhost:8000 (`make ui`)
    illiquid bench                time each stage and the bond maths (writes out/benchmark.json)
    illiquid simulate --out DIR   generate a practice market into DIR
    illiquid check DIR            load and check the input files in DIR
"""

import argparse
import sys
import time

from illiquid import __version__


def _run(args: argparse.Namespace) -> None:
    from illiquid.engine import run_pipeline, write_outputs
    from illiquid.evaluation.metrics import summary_text

    started = time.time()
    print(f"illiquid v{__version__}: valuing bonds from {args.data_dir} ...")
    result = run_pipeline(args.data_dir, args.as_of)
    paths = write_outputs(result, args.out)
    run = result.metrics["run"]

    print(result.data_report)
    print(f"Valued {run['bonds_valued']} bonds on {run['value_date']} using {run['trades_used']} trades.\n")
    print(summary_text(result.metrics))
    print("\nSample of today's valuations (90% price range):")
    sample = result.valuations[["bond_id", "rating", "price", "price_low_90", "price_high_90", "days_since_trade"]]
    print(sample.head(8).round(3).to_string(index=False))
    print(f"\nWrote: {', '.join(str(p) for p in paths)}")
    print(f"Done in {time.time() - started:.1f} s.")


def _serve(args: argparse.Namespace) -> None:
    try:
        import uvicorn

        from illiquid.web.app import app, load_sample
    except ImportError:
        raise SystemExit("The web UI needs the 'web' dependency group: run `make ui` (or uv sync --group web).") from None

    print("Preparing results for the sample data (about a minute the first time, then cached) ...")
    load_sample()
    print(f"Stillwater is running on http://localhost:{args.port}  (Ctrl+C to stop)")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


def _bench(args: argparse.Namespace) -> None:
    from illiquid.evaluation.benchmark import run_benchmark, write_benchmark

    print(f"Benchmarking on {args.data_dir} (about a minute) ...")
    report = run_benchmark(args.data_dir)
    print("Pipeline seconds:")
    for stage, seconds in report["pipeline_seconds"].items():
        print(f"  {stage:<38} {seconds:>7}")
    print("Bond maths, calls per second:")
    for name, rate in report["bond_maths_per_second"].items():
        print(f"  {name:<38} {rate:>7,}")
    print(f"Wrote {write_benchmark(report)}")


def _simulate(args: argparse.Namespace) -> None:
    from illiquid.data.simulator import SimulationConfig, simulate_market, write_market

    market = simulate_market(SimulationConfig(seed=args.seed))
    write_market(market, args.out)
    print(
        f"Wrote practice market to {args.out}: {len(market.bonds)} bonds, "
        f"{len(market.trades)} trades, {len(market.truth)} answer-key rows (seed {args.seed})."
    )


def _check(args: argparse.Namespace) -> None:
    from illiquid.data import load_market

    market = load_market(args.data_dir)
    print(
        f"Loaded {len(market.bonds)} bonds, {len(market.trades)} trades, "
        f"{market.curve_points['date'].nunique()} curve dates from {args.data_dir}."
    )
    print(market.problem_summary())


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="illiquid", description="Valuation engine for rarely traded bonds.")
    commands = parser.add_subparsers(dest="command")

    run = commands.add_parser("run", help="backtest, scorecard and today's valuations")
    run.add_argument("--data-dir", default="data/sample", help="folder with bonds.csv, trades.csv, riskfree_curve.csv")
    run.add_argument("--out", default="out", help="folder to write valuations.csv, predictions.csv, metrics.json")
    run.add_argument("--as-of", default=None, help="value bonds on this date (YYYY-MM-DD) using only earlier data")
    run.set_defaults(handler=_run)

    serve = commands.add_parser("serve", help="start the web UI and its API")
    serve.add_argument("--host", default="127.0.0.1", help="address to listen on (0.0.0.0 inside Docker)")
    serve.add_argument("--port", type=int, default=8000, help="port to listen on")
    serve.set_defaults(handler=_serve)

    bench = commands.add_parser("bench", help="time each stage and the bond maths")
    bench.add_argument("--data-dir", default="data/sample", help="folder with the three CSV files")
    bench.set_defaults(handler=_bench)

    simulate = commands.add_parser("simulate", help="generate a practice market")
    simulate.add_argument("--out", default="data/sample", help="folder to write the CSV files into")
    simulate.add_argument("--seed", type=int, default=42, help="random seed (same seed = same market)")
    simulate.set_defaults(handler=_simulate)

    check = commands.add_parser("check", help="load and check input files")
    check.add_argument("data_dir", nargs="?", default="data/sample", help="folder with the three CSV files")
    check.set_defaults(handler=_check)

    args = parser.parse_args(argv)
    if args.command is None:
        print(f"illiquid v{__version__}. Try: illiquid run   (or illiquid --help)")
        return
    from illiquid.data import DataError

    try:
        args.handler(args)
    except DataError as error:  # a problem with the input: one clear line, no traceback
        print(f"Input error: {error}", file=sys.stderr)
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
