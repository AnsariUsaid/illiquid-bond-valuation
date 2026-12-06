# Stillwater: fair prices for bonds that rarely trade

**Problem 2: Illiquid Asset Valuation & Uncertainty Calibration.** Stillwater prices corporate
bonds that trade rarely or never. For every bond it gives a fair price today and price ranges
(50 / 80 / 90 / 95%) whose promised coverage is checked against what actually happened next.
Everything is learned at run time from the data it is given: no pretrained model, no lookup tables.

## Run it (one command)

```bash
make docker-run
```

Needs only Docker. It builds the image (pinned Python, pinned uv, locked dependencies) and runs
the whole pipeline on the sample data. Measured from a fresh clone (Apple M1, Docker with 8 CPUs and 4 GB):
about 70 s to build without cache (Python base image already downloaded) and 60 s to run, 2 min 13 s in total.

Without Docker (needs [uv](https://docs.astral.sh/uv/); it fetches Python 3.12 by itself):

```bash
make run
```

Both print a scorecard and write three files to `out/`. On the sample data (seed 42, Apple M1,
8 cores, 8 GB RAM) the run takes about 50 s. The very first `make run` also installs the
dependencies, about 50 s more.

## What you get

| File | One row per | What is in it |
|---|---|---|
| `out/valuations.csv` | bond | Today's fair clean price (per 100 face), 50/80/90/95% price ranges, the spread behind it and how it was built (model, company correction, last-trade gap, trust), days since last trade, and `calibrated` (False = too little history, range is a rough first guess) |
| `out/predictions.csv` | past trade | The walk-forward replay: what we guessed *before* each trade happened, the range we gave, the two baselines, and whether the trade landed inside |
| `out/metrics.json` | run | The scorecard: accuracy vs baselines, promised vs actual coverage (overall, by staleness, by rating), and accuracy vs the hidden true values when an answer key exists |

Sample scorecard (seed 42; 359 bonds valued on 2025-06-30; 7,388 of the 7,861 trades were guessed before they happened):

| Average price miss on the next trade (Rs per 100) | Our model | Baseline |
|---|---|---|
| vs last trade price (7,209 trades that had an earlier trade) | **0.62** | 0.83 |
| vs peer average of similar bonds (all 7,388 trades) | **0.63** | 1.45 |

| Promised range | 50% | 80% | 90% | 95% |
|---|---|---|---|---|
| Next trades that landed inside | 50.1% | 80.1% | 90.1% | 95.0% |

Each staleness group (last traded 0-7, 8-30, 31-90, over 90 days ago) covers 89.9-90.9% at 90%.

## Run it on your own data

Put three CSV files in one folder (format below), then:

```bash
uv run --frozen illiquid check path/to/folder
```

```bash
uv run --frozen illiquid run --data-dir path/to/folder --out out/mine
```

```bash
uv run --frozen illiquid run --data-dir path/to/folder --as-of 2025-03-31
```

`check` only reads and validates the files. `--as-of` values the bonds on that date using only
earlier data; without it the engine values on the next business day after the last data it has.

With Docker, mount the folder in and the output folder out:

```bash
docker run --rm -v "$PWD/path/to/folder:/data" -v "$PWD/out:/app/out" yubi-illiquid-valuation illiquid run --data-dir /data
```

### Input format

Dates are `YYYY-MM-DD`. Rates and coupons are decimals (`0.085` = 8.5%). Prices are clean prices per 100 face.

| File | Columns |
|---|---|
| `bonds.csv` | `bond_id, issuer_id, issue_date, maturity_date, coupon_rate, frequency (1/2/4/12), day_count (ACT/ACT-ICMA, 30/360, ACT/365F), rating (AAA..BBB-), sector, seniority (senior_secured / senior_unsecured / subordinated), issue_size` |
| `trades.csv` | `trade_date, bond_id, clean_price, quantity` |
| `riskfree_curve.csv` | `date, tenor_years, zero_rate` |

- **`zero_rate` must be a continuously compounded zero rate**, not a coupon-bond yield to maturity
  (for India, the CCIL zero curve). Each curve date needs at least 5 tenors reaching out to 5 years or more.
- A bad row is dropped, never guessed at; the run prints how many rows were dropped and why.
  A file that cannot be read at all (wrong encoding, missing columns) stops the run with a one-line error.
- `truth.csv` (`date, bond_id, true_spread_bps, true_clean_price`) is optional. It only exists for
  practice data and is used only for scoring, never for fitting.

## How it works

```
bonds.csv, trades.csv, riskfree_curve.csv
  │
  ▼  data/loader.py        read row by row, drop and explain bad rows
  ▼  curves/               fit a smooth Nelson-Siegel curve to each day's zero rates
  ▼  models/spreads.py     turn every trade price into a Z-spread (bonds/: day counts, cash flows, pricing)
  ▼  evaluation/backtest.py  replay history one day at a time, for each day:
  │      1. GUESS   value every bond using only trades from before today
  │      2. REVEAL  compare with today's trades
  │      3. LEARN   update the range calibrators and the trust learner (used from tomorrow)
  ▼  models/estimator.py   value every bond on the valuation date:
  │      spread = similar-bonds model (gradient-boosted trees on rating, sector, seniority, maturity, size, coupon)
  │             + company correction (shrunk towards 0 when the company has few trades)
  │             + trust x the bond's own last-trade gap (trust learned per staleness group)
  ▼  uncertainty/          range = spread ± q × unsureness, q from adaptive conformal calibration,
  │                        one calibrator per staleness group plus one for the BBB band;
  │                        both range ends repriced into clean prices with the bond maths
  ▼
out/valuations.csv, out/predictions.csv, out/metrics.json
```

`engine.py` runs these stages in order; `cli.py` and `web/app.py` are thin layers on top of it.
`data/simulator.py` generates the practice market (sample data and tests): bonds, trades and a
hidden true spread for every bond on every day.

## The web UI

```bash
make ui
```

Needs Node 20+ as well. It builds the React app and opens it on http://localhost:8000. The first start
prepares results for the sample data (about a minute), then caches them. After that,
`make serve` opens it in seconds without rebuilding. Four pages: an overview, a bond explorer
(price, range and how the price was built), range honesty (promised vs actual coverage) and a run
page where you can upload your own three files. The UI is for local use; the Docker image runs the engine only.

## Tests

```bash
make test
```

The suite covers bond maths against textbook and closed-form cases, property tests (price falls as spread rises,
ranges are nested, lower ≤ price ≤ upper), messy and broken input files, a no-look-ahead check
(changing data after the valuation date changes nothing), repeatability, adversarial markets
(fat-finger trades, market shocks, missing curve days, tiny data) and the web API.
`make docker-test` runs the same suite inside the container. `make bench` times each stage.

## Reproducibility

- Dependencies are pinned exactly in `pyproject.toml` and `uv.lock`; `--frozen` refuses to run if
  they disagree. The Docker image pins Python 3.12 and uv 0.12.9.
- The same input files give the same output on the same machine type (tested). Floating-point
  results can differ in the last digits across CPU types.
- Model training uses 2 threads by default. More threads made a run about 2x slower on an ordinary
  laptop because the threads fight each other. Set `OMP_NUM_THREADS` to override.

## Scope and limits

- **Supported:** fixed-coupon bullet bonds, investment grade (AAA to BBB-), the three day counts above.
  **Out of scope:** floating-rate, callable/putable and amortising bonds, high-yield and defaulted bonds,
  and the SEBI leap-year day-count variant.
- **The sample data is a best case.** It is generated by a simulator whose spreads have the same
  ingredients our model uses. Real data will be harder; the scorecard is designed to show that honestly.
- **The ranges are for the next trade price**, which is the fair value plus trade noise. That is what
  you can check in real life. Against the hidden true value they are wider than needed (about 96%
  of true values fall inside the 90% range).
- **Coverage by rating is not all on target.** Most rating bands cover 89.7-91.4% at 90%, but A- (86%)
  and BBB- (87%) run short: few trades to learn from. `metrics.json` reports this split.
- **90% is a target, not a guarantee.** Conformal ranges promise exact coverage only when the
  future behaves like the past. Markets drift, so the calibrators adjust after every trade;
  after a sudden shock, coverage dips for a few weeks before it recovers.
