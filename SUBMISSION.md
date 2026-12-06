**Submission Header:** Problem 2 – Illiquid Asset Valuation & Uncertainty Calibration

**Candidate Name:** Ansari Usaid Anzer

**Institution & Roll Identifier:** Vellore Institute of Technology, Vellore | 23BCE0574

**GitHub Repository Link:** https://github.com/AnsariUsaid/illiquid-bond-valuation

**Target Commit Hash:** 5fb9c2b002a61adde74f7962c0288cb65dea9fb5

## 1. Problem Definition
Most Indian corporate bonds rarely trade, yet desks need a daily fair price for each with an honest error bar: a 90% range must hold ~90% of next outcomes for fresh and stale bonds alike, not just on average.

## 2. Solution Approach with usecase
1. The user supplies three CSVs: term sheets, trades, government zero curve (`make run` uses a generated practice market).
2. The engine replays history day by day, guessing each trade *before* seeing it and learning from the miss.
3. Per bond it outputs a fair price, 50/80/90/95% price ranges, its breakdown, and a calibrated flag.
4. A scorecard compares accuracy with baselines and promised with actual coverage.

**Trade-offs:**
- Model the credit spread, not the price (spreads compare across maturities).
- Calibrate against the next *trade*, which is checkable, not an unobservable "true value".
- Reject out-of-scope rows (high yield, bad data) rather than misprice them.

## 3. User Interface Design
A local React app (`make ui`): overview; bond explorer (price, range, trust in the last trade); range honesty by staleness and rating; upload-and-run with live progress.

## 4. System Architecture & Technical Approach
**Formulation:** price = cash flows discounted at the zero curve + spread *s*. Estimate *s*, then reprice.
- **Curve:** a daily Nelson-Siegel fit (grid-searched τ, then least squares), flat beyond the published tenors.
- **Spread:** gradient-boosted trees (scikit-learn, absolute-error loss) on rating, sector, seniority, maturity, size and coupon; no ids, so no memorising names. On top come an issuer correction shrunk by *n/(n+5)*, then *trust × the last-trade gap*, with trust learned out of sample.
- **Uncertainty:** the range multiplier is a conformal quantile of |miss|/unsureness. Adaptive Conformal Inference (γ = 0.01) updates it after every trade to track drift, with one calibrator per staleness group plus BBB (Mondrian). Range ends are repriced exactly, since price is monotone in spread.
- **Speed:** Z-spread solves reuse discounted cash flows inside Brent's method (40 s → 1.7 s for 7.9k trades).

## 5. Invariants, Concurrency & Edge Conditions
**Invariants (tested):**
- No look-ahead: altering data after the valuation date changes nothing.
- Lower ≤ price ≤ upper, with nested ranges.
- Price falls as spread rises (Hypothesis property tests).
- Regular coupons are exactly c/f.
- The same input gives the same output.
- Outputs are strict JSON.

**Edge and adversarial cases:**
- Broken files: Latin-1, ragged rows, trailing commas, `inf`, percent typos, duplicate headers.
- Never-traded bonds, thin or missing curves, too little history.
- Fat-finger trades, a market shock, and both together.

**Concurrency:** the web API runs one job at a time, under a lock, and writes its cache atomically.

## 6. Empirical Benchmarks & Performance Metrics
Environment: Apple M1 (8 cores, 8 GB), Python 3.12, 2 training threads. Data: practice market, seed 42: 359 bonds and 7,861 trades over 18 months, walk-forward, retrained weekly.

- **Next-trade price error** (mean absolute, Rs per 100): **0.62** vs 0.83 for last price (7,209 trades with an earlier trade); **0.63** vs 1.45 for peer average (all 7,388).
- **Coverage** (50/80/90/95%): 50.1 / 80.1 / 90.1 / 95.0%. The 90% range covers 89.9–90.9% in every staleness group; A- and BBB- run short (86–87%).
- **Against the hidden true spread:** 14.4 bp error, vs 38.7 bp for the peer average.
- **Runtime:** a full run takes 43 s, 91% of it in the replay. Bond maths reaches 16k prices/s and 5.2k Z-spread solves/s.

## 7. Trade-Off Analysis & Scalability Limits
- **Full replay on every run:** an honest scorecard and warm calibrators, at O(days × bonds) cost.
- **Trees, not a Bayesian model:** fast and outlier-robust; conformal calibration supplies the uncertainty.
- **Two threads:** eight ran 2× slower (oversubscription).

**At 10× data**, the replay dominates. **Remediation:** value only bonds that trade that day, cache cash-flow schedules, parallelise days between refits; in production, persist calibrator and trust state and run incrementally.

## 8. AI Assistance Audit Log (Mandatory)
**Tools:** Claude Code (Anthropic Claude models) for code and tests.

**Flaw: honest on average, dishonest by group.**
- *What happened:* the AI-built calibrator used one shared (marginal conformal) multiplier. The aggregate test passed: 90.3% coverage on 7,357 unseen trades. Building a UI panel, I split them by days since last trade:

| 90% coverage | 0–7 days | 8–30 days | 31–90 days | 90+ / never |
|---|---|---|---|---|
| Before | 92.0% | 91.3% | 86.6% | 83.3% |
| After | 90.0% | 90.2% | 90.3% | 90.7% |

- *Diagnosis:* median misses grew from 12.4 to 19.1 bp with staleness, but estimated unsureness only from 20.5 to 21.3 bp. One multiplier can fix the average, not the shape.
- *Fix:* Mondrian (group-conditional) conformal: a separate self-correcting multiplier per staleness group, plus a per-group regression test.
- *Lesson:* AI logic can be valid and pass aggregate tests yet mislead on subsets; validate per group.
