<!-- generated:a578d663f475 -->
## Registered 2026-12-29

> **Not investment advice.** This is a research project about past sector behaviour. It recommends nothing.

**When** the regime is Growth+ / Inflation+: Energy (XEG) +50%, Materials (XMA) +50%. **Otherwise:** XIC. **Holding period:** until the trigger is off (checked monthly). **Costs:** 10 basis points.

**Data in use: daily returns.** This is the full version, which runs only on a computer that holds the daily file. The public app uses monthly returns, so its results differ from these.

Data as of 2026-12-24, input hash `4f6f3683e021`, seed 42,
10,000 bootstrap resamples.

**Primary panel, 2006-01-03 to 2026-12-24.** *Registered strategy: all three tests decide. N = 20 is its own registered count.*

In-sample Sharpe 0.23 → out-of-sample 0.49. After 10bp costs: 0.47. PBO = 0.48. DSR vs benchmark = 0.25 (DSR vs cash = 0.92, not counted). **Verdict: this strategy fails 3 of 3 tests, so it is not shown to work.**

XIC bought and held had 0.26 in-sample and 0.58 out-of-sample, so the strategy's lead went from -0.03 to -0.11 after costs.

- Fails: its out-of-sample Sharpe ratio is not shown to be better than XIC's (p = 0.79; below 0.05 is needed).
- Fails: the best past setting too often fell in the bottom half afterwards (PBO = 0.48; below 0.05 is needed).
- Fails: after 20 trials, luck could explain its best return above XIC's (DSR vs benchmark = 0.25; above 0.95 is needed).

**Secondary panel, 2012-02-01 to 2026-12-24.** *Registered strategy: all three tests decide. N = 20 is its own registered count.*

In-sample Sharpe 0.20 → out-of-sample 0.74. After 10bp costs: 0.72. PBO = 0.19. DSR vs benchmark = 0.31 (DSR vs cash = 0.94, not counted). **Verdict: this strategy fails 3 of 3 tests, so it is not shown to work.**

XIC bought and held had 0.58 in-sample and 0.69 out-of-sample, so the strategy's lead went from -0.38 to +0.03 after costs.

- Fails: its out-of-sample Sharpe ratio is not shown to be better than XIC's (p = 0.40; below 0.05 is needed).
- Fails: the best past setting too often fell in the bottom half afterwards (PBO = 0.19; below 0.05 is needed).
- Fails: after 20 trials, luck could explain its best return above XIC's (DSR vs benchmark = 0.31; above 0.95 is needed).

| Panel | Sharpe minus XIC's, later months | p-value | Trials (N) |
| --- | --- | --- | --- |
| Primary | -0.11 (-0.37 to +0.14) | 0.790 | 20 |
| Secondary | +0.03 (-0.33 to +0.37) | 0.396 | 20 |

**Read the two comparisons with XIC together.** The Deflated Sharpe against the benchmark looks at return only, so it gives no credit for taking less risk. The bootstrap test compares Sharpe ratios, so it does. A rule that is sometimes in cash cannot be judged fairly on either one alone.
<!-- /generated:a578d663f475 -->
