"""Command-line entry point.

    illiquid                      show a short status message
    illiquid simulate --out DIR   generate a practice market into DIR
    illiquid check DIR            load and check the input files in DIR

`make run` will grow into: load data -> fit -> value bonds -> write results.
"""

import argparse

from illiquid import __version__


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

    simulate = commands.add_parser("simulate", help="generate a practice market")
    simulate.add_argument("--out", default="data/sample", help="folder to write the CSV files into")
    simulate.add_argument("--seed", type=int, default=42, help="random seed (same seed = same market)")
    simulate.set_defaults(handler=_simulate)

    check = commands.add_parser("check", help="load and check input files")
    check.add_argument("data_dir", nargs="?", default="data/sample", help="folder with the three CSV files")
    check.set_defaults(handler=_check)

    args = parser.parse_args(argv)
    if args.command is None:
        print(f"illiquid v{__version__}: skeleton is working.")
        return
    args.handler(args)


if __name__ == "__main__":
    main()
