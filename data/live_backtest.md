<!-- generated:live rule -->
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

## The predictions

**This record does not exist to show that the rule works.** It exists to show whether a prediction made in advance holds up. The rule was fixed first, its backtest was published next, and the record starts after both. If the rule ever changes, a new record starts.

**The choice of rule was not fully blind.** Its backtest had not been run, but the results of both sectors in this regime had already been published by this project.

**What the backtest found**

- **Primary panel, 2006-01-03 to 2026-12-24:** this strategy fails 3 of 3 tests, so it is not shown to work. In the later months its Sharpe ratio after costs was 0.47, against 0.58 for XIC. The difference is -0.11 (95% interval -0.37 to +0.14, not distinguishable from zero in this sample). p = 0.79, PBO = 0.48, DSR vs benchmark = 0.25.
- **Secondary panel, 2012-02-01 to 2026-12-24:** this strategy fails 3 of 3 tests, so it is not shown to work. In the later months its Sharpe ratio after costs was 0.72, against 0.69 for XIC. The difference is +0.03 (95% interval -0.33 to +0.37, not distinguishable from zero in this sample). p = 0.40, PBO = 0.19, DSR vs benchmark = 0.31.

Over the whole primary panel the rule earned 0.6% a year less than XIC, after costs.

### 1. Value against XIC

**What we therefore expect**

The live record will track XIC within noise, because the backtest shows no edge that can be told apart from zero. After 756 trading days, the live portfolio should be worth between 0.76 and 1.46 times as much as XIC. That is the 95% range for chance alone.

**What it means if it holds**

A null result published in advance will have come true on data that did not exist yet. That is worth more than a good backtest, because nobody could fit it to the answer.

**How strong the test is**

The range is wide, so it is easy to stay inside. Over 3 years, only a true lead or shortfall of about 17% a year would be likely to break it (80% of the time). A smaller edge could exist and go unnoticed.

The prediction is judged after 252, 504 and 756 trading days, and the last one decides. Outside its regime the rule holds XIC, so it cannot differ from it. In the backtest it held something else on 31% of days. If the live record has done so on fewer than 63 days, the answer is *not tested*, not *held up*.

### 2. Signal path

**What we expect:** the rule will hold energy and materials instead of XIC on **3% to 56%** of the first 756 trading days. The middle estimate is 25%, and in the past it was 31% of months.

**When it is judged:** once, after 756 trading days, about January 2030 if the record starts now. It uses no returns, only the regime readings.

**How strong the test is:** regimes last for months, so a short record says little. After 126 days, anything from 0% to 100% would be ordinary. Even after 756 days the interval is wider than the 50 points wanted, so **this prediction can hardly fail**. It would catch a regime that is stuck on or off, and little else.

**When it is not a test:** if more than 10% of the days have no signal file.

| After trading days | Days away from XIC, 95% interval | Middle | Past stretches inside, before widening |
| --- | --- | --- | --- |
| 126 | 0% to 100% | 0% | 89% |
| 252 | 0% to 75% | 9% | 92% |
| 504 | 0% to 62% | 21% | 95% |
| 756 ← judged | 3% to 56% | 25% | 100% |

### 3. Tracking error against XIC

**What we expect:** on days away from XIC, the tracking error will be **10% to 21% a year** once there are 252 such days. With fewer days the interval is wider, as the table shows. On days in XIC it is zero. So the figure for the whole portfolio is this one times the square root of the share of days away. At the past share, that is 6% to 11% a year. The backtest had 8.6%.

**When it is judged:** once, after 252 trading days (about January 2028 if the record starts now), if the rule has then been away from XIC on at least 63 days. If not, at the next of 504, 756 days.

**When it is not a test:** if that never happens. The estimated chance of enough days away is 25% by day 252, 65% by day 504, 88% by day 756.

**How strong the test is:** this one can fail. It would do so if energy and materials moved much more, or much less, differently from the market than in the past.

| Days away from XIC | Tracking error on those days, 95% interval | Middle | Past stretches inside, before widening |
| --- | --- | --- | --- |
| 63 or more | 8.2% to 23.7% | 14.9% | 88% |
| 126 or more | 8.9% to 22.7% | 15.2% | 87% |
| 252 or more | 10.5% to 20.8% | 15.3% | 78% |

**Three predictions, more chances to fail.** Each is judged on its own at 95%. Even if all three methods are right, there is about a 14% chance that at least one fails.

## Primary panel in full

| Sample | Portfolio | Costs | CAGR | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Months ahead of XIC | Turnover a year | Costs a year |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| First 60 months | Strategy | Gross | 5.26% | 24.8% | 0.23 | 0.31 | -51.1% | 0.10 | 39% | 5.45x | 0.0 bp |
| First 60 months | XIC buy and hold | Gross | 5.90% | 22.2% | 0.26 | 0.35 | -48.2% | 0.12 | n/a | 0.20x | 0.0 bp |
| First 60 months | Equal-weight sectors | Gross | 8.94% | 27.2% | 0.36 | 0.49 | -53.3% | 0.17 | 54% | 0.59x | 0.0 bp |
| First 60 months | Strategy | Net | 4.69% | 24.8% | 0.21 | 0.28 | -51.3% | 0.09 | 46% | 5.45x | 54.5 bp |
| First 60 months | XIC buy and hold | Net | 5.88% | 22.2% | 0.26 | 0.35 | -48.2% | 0.12 | n/a | 0.20x | 2.0 bp |
| First 60 months | Equal-weight sectors | Net | 8.87% | 27.2% | 0.36 | 0.49 | -53.4% | 0.17 | 54% | 0.59x | 5.9 bp |
| Later months | Strategy | Gross | 9.18% | 18.0% | 0.49 | 0.67 | -37.2% | 0.25 | 36% | 3.22x | 0.0 bp |
| Later months | XIC buy and hold | Gross | 9.33% | 14.4% | 0.58 | 0.79 | -37.2% | 0.25 | n/a | 0.00x | 0.0 bp |
| Later months | Equal-weight sectors | Gross | 8.43% | 18.7% | 0.44 | 0.61 | -47.5% | 0.18 | 43% | 0.42x | 0.0 bp |
| Later months | Strategy | Net | 8.83% | 18.0% | 0.47 | 0.64 | -37.2% | 0.24 | 41% | 3.22x | 32.2 bp |
| Later months | XIC buy and hold | Net | 9.33% | 14.4% | 0.58 | 0.79 | -37.2% | 0.25 | n/a | 0.00x | 0.0 bp |
| Later months | Equal-weight sectors | Net | 8.38% | 18.7% | 0.44 | 0.60 | -47.7% | 0.18 | 43% | 0.42x | 4.2 bp |
| Whole period | Strategy | Gross | 8.23% | 19.8% | 0.41 | 0.55 | -51.1% | 0.16 | 37% | 3.75x | 0.0 bp |
| Whole period | XIC buy and hold | Gross | 8.50% | 16.6% | 0.47 | 0.63 | -48.2% | 0.18 | n/a | 0.05x | 0.0 bp |
| Whole period | Equal-weight sectors | Gross | 8.55% | 21.1% | 0.41 | 0.56 | -53.3% | 0.16 | 46% | 0.46x | 0.0 bp |
| Whole period | Strategy | Net | 7.83% | 19.8% | 0.39 | 0.53 | -51.3% | 0.15 | 42% | 3.75x | 37.5 bp |
| Whole period | XIC buy and hold | Net | 8.50% | 16.6% | 0.47 | 0.63 | -48.2% | 0.18 | n/a | 0.05x | 0.5 bp |
| Whole period | Equal-weight sectors | Net | 8.50% | 21.1% | 0.41 | 0.56 | -53.4% | 0.16 | 46% | 0.46x | 4.6 bp |

| Holding period | CAGR | XIC's CAGR | Sharpe |
| --- | --- | --- | --- |
| Until the trigger is off (checked monthly) ← yours | 7.8% | 8.5% | 0.39 |
| 2 months after the trigger was last on | 6.8% | 8.5% | 0.34 |
| 3 months after the trigger was last on | 7.4% | 8.5% | 0.35 |
| 6 months after the trigger was last on | 8.6% | 8.5% | 0.39 |
| 12 months after the trigger was last on | 6.2% | 8.5% | 0.30 |

After costs, whole period, for every holding period that was registered.

| Portfolio | Execution | CAGR | Sharpe |
| --- | --- | --- | --- |
| Strategy | next_close (governs) | 7.83% | 0.39 |
| XIC buy and hold | next_close (governs) | 8.50% | 0.47 |
| Strategy | same_close (comparison only) | 8.63% | 0.43 |
| XIC buy and hold | same_close (comparison only) | 8.50% | 0.47 |

**Execution:** a signal known at one day's close is traded at the next day's close (`next_close`), and that mode governs. `same_close` would assume execution in the closing auction on the signal date. It is shown only so that the gap is visible, over the same days.

## Secondary panel in full

| Sample | Portfolio | Costs | CAGR | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Months ahead of XIC | Turnover a year | Costs a year |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| First 60 months | Strategy | Gross | 2.65% | 13.3% | 0.20 | 0.27 | -32.4% | 0.08 | 34% | 3.42x | 0.0 bp |
| First 60 months | XIC buy and hold | Gross | 7.23% | 11.8% | 0.58 | 0.82 | -21.8% | 0.33 | n/a | 0.20x | 0.0 bp |
| First 60 months | Equal-weight sectors | Gross | 2.75% | 14.3% | 0.20 | 0.28 | -31.0% | 0.09 | 31% | 0.57x | 0.0 bp |
| First 60 months | Strategy | Net | 2.30% | 13.3% | 0.18 | 0.24 | -32.9% | 0.07 | 39% | 3.42x | 34.2 bp |
| First 60 months | XIC buy and hold | Net | 7.21% | 11.8% | 0.58 | 0.81 | -21.8% | 0.33 | n/a | 0.20x | 2.0 bp |
| First 60 months | Equal-weight sectors | Net | 2.69% | 14.3% | 0.20 | 0.28 | -31.0% | 0.09 | 31% | 0.57x | 5.7 bp |
| Later months | Strategy | Gross | 15.62% | 19.4% | 0.74 | 1.02 | -37.2% | 0.42 | 42% | 3.36x | 0.0 bp |
| Later months | XIC buy and hold | Gross | 12.00% | 15.2% | 0.69 | 0.93 | -37.2% | 0.32 | n/a | 0.00x | 0.0 bp |
| Later months | Equal-weight sectors | Gross | 13.50% | 16.9% | 0.71 | 0.97 | -42.6% | 0.32 | 47% | 0.43x | 0.0 bp |
| Later months | Strategy | Net | 15.23% | 19.4% | 0.72 | 0.99 | -37.2% | 0.41 | 47% | 3.36x | 33.6 bp |
| Later months | XIC buy and hold | Net | 12.00% | 15.2% | 0.69 | 0.93 | -37.2% | 0.32 | n/a | 0.00x | 0.0 bp |
| Later months | Equal-weight sectors | Net | 13.45% | 16.9% | 0.71 | 0.97 | -42.6% | 0.32 | 47% | 0.43x | 4.3 bp |
| Whole period | Strategy | Gross | 11.09% | 17.6% | 0.59 | 0.82 | -37.2% | 0.30 | 39% | 3.38x | 0.0 bp |
| Whole period | XIC buy and hold | Gross | 10.38% | 14.1% | 0.65 | 0.89 | -37.2% | 0.28 | n/a | 0.07x | 0.0 bp |
| Whole period | Equal-weight sectors | Gross | 9.77% | 16.1% | 0.56 | 0.77 | -42.6% | 0.23 | 41% | 0.48x | 0.0 bp |
| Whole period | Strategy | Net | 10.72% | 17.6% | 0.57 | 0.79 | -37.2% | 0.29 | 44% | 3.38x | 33.8 bp |
| Whole period | XIC buy and hold | Net | 10.37% | 14.1% | 0.65 | 0.89 | -37.2% | 0.28 | n/a | 0.07x | 0.7 bp |
| Whole period | Equal-weight sectors | Net | 9.72% | 16.1% | 0.56 | 0.76 | -42.6% | 0.23 | 41% | 0.48x | 4.8 bp |

| Holding period | CAGR | XIC's CAGR | Sharpe |
| --- | --- | --- | --- |
| Until the trigger is off (checked monthly) ← yours | 10.7% | 10.4% | 0.57 |
| 2 months after the trigger was last on | 9.0% | 10.4% | 0.48 |
| 3 months after the trigger was last on | 9.5% | 10.4% | 0.49 |
| 6 months after the trigger was last on | 10.1% | 10.4% | 0.51 |
| 12 months after the trigger was last on | 6.6% | 10.4% | 0.34 |

After costs, whole period, for every holding period that was registered.

| Portfolio | Execution | CAGR | Sharpe |
| --- | --- | --- | --- |
| Strategy | next_close (governs) | 10.72% | 0.57 |
| XIC buy and hold | next_close (governs) | 10.37% | 0.65 |
| Strategy | same_close (comparison only) | 11.35% | 0.61 |
| XIC buy and hold | same_close (comparison only) | 10.37% | 0.65 |

**Execution:** a signal known at one day's close is traded at the next day's close (`next_close`), and that mode governs. `same_close` would assume execution in the closing auction on the signal date. It is shown only so that the gap is visible, over the same days.
<!-- /generated:live rule -->
