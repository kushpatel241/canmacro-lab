<!-- generated:strategy -->
# Strategy tests: XIC above its moving average

> **Not investment advice.** This is a research project about past sector behaviour. It recommends nothing.

Data as of 2026-12-24, input hash `4f6f3683e021`, seed 42,
10,000 bootstrap resamples, 120 registered trials. The rule, the 30
lookbacks and the pass marks were fixed in PREREGISTRATION.md, section 5, before this was run. The
DSR vs benchmark was added after those results were seen (section 6).

Hold XIC when its total-return price is above its own moving average at the month-end close, otherwise hold cash. The lookback is chosen once a year from 30 candidates, using only the past. This rule was picked because it is simple, to exercise the tests. It is not a recommendation.

**Primary panel, 2011-01-04 to 2026-12-24.** *Registered strategy: all three tests decide. N = 120 is its own registered count.*

In-sample Sharpe 0.70 → out-of-sample 0.80. After 10bp costs: 0.76. PBO = 0.21. DSR vs benchmark = 0.12 (DSR vs cash = 0.97, not counted). **Verdict: this strategy fails 3 of 3 tests, so it is not shown to work.**

XIC bought and held had 0.31 in-sample and 0.58 out-of-sample, so the strategy's lead went from +0.39 to +0.18 after costs.

- Fails: its out-of-sample Sharpe ratio is not shown to be better than XIC's (p = 0.14; below 0.05 is needed).
- Fails: the best past setting too often fell in the bottom half afterwards (PBO = 0.21; below 0.05 is needed).
- Fails: after 120 trials, luck could explain its best return above XIC's (DSR vs benchmark = 0.12; above 0.95 is needed).

**Secondary panel, 2017-02-01 to 2026-12-24.** *Registered strategy: all three tests decide. N = 120 is its own registered count.*

In-sample Sharpe 0.99 → out-of-sample 0.75. After 10bp costs: 0.71. PBO = 0.25. DSR vs benchmark = 0.07 (DSR vs cash = 0.99, not counted). **Verdict: this strategy fails 3 of 3 tests, so it is not shown to work.**

XIC bought and held had 0.56 in-sample and 0.69 out-of-sample, so the strategy's lead went from +0.43 to +0.03 after costs.

- Fails: its out-of-sample Sharpe ratio is not shown to be better than XIC's (p = 0.40; below 0.05 is needed).
- Fails: the best past setting too often fell in the bottom half afterwards (PBO = 0.25; below 0.05 is needed).
- Fails: after 120 trials, luck could explain its best return above XIC's (DSR vs benchmark = 0.07; above 0.95 is needed).

**Execution:** a signal known at one day's close is traded at the next day's close (`next_close`), and that mode governs. `same_close` would assume execution in the closing auction on the signal date. It is shown only so that the gap is visible, over the same days. This rule reads the closing price itself, so trading at that same close is impossible.

## In-sample against out-of-sample

| Panel | Execution | In-sample | Out-of-sample | Change | Out-of-sample after costs | XIC in-sample | XIC out-of-sample |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Primary | next_close (governs) | 0.70 | 0.80 | +0.10 | 0.76 | 0.31 | 0.58 |
| Primary | same_close (not achievable, comparison only) | 0.75 | 0.78 | +0.03 | 0.75 | 0.31 | 0.58 |
| Secondary | next_close (governs) | 0.99 | 0.75 | -0.24 | 0.71 | 0.56 | 0.69 |
| Secondary | same_close (not achievable, comparison only) | 1.04 | 0.84 | -0.20 | 0.80 | 0.56 | 0.69 |

In-sample is the average, over the yearly choices, of the Sharpe ratio the chosen lookback had shown up to then. Out-of-sample is one portfolio joined from what each choice earned afterwards. The two cover different years, so XIC is shown for the same periods. Both are before costs unless marked.

### Why out-of-sample can look better than in-sample

| Panel | Series | In-sample | In-sample without 2008-09 | Out-of-sample | Change |
| --- | --- | --- | --- | --- | --- |
| Primary | Lookback chosen each year | 0.70 | 0.75 | 0.80 | +0.10 |
| Primary | Same lookback throughout, average of all | 0.42 | 0.56 | 0.63 | +0.21 |
| Primary | XIC buy and hold | 0.31 | 0.54 | 0.58 | +0.28 |
| Secondary | Lookback chosen each year | 0.99 | n/a (starts later) | 0.75 | -0.24 |
| Secondary | Same lookback throughout, average of all | 0.63 | n/a (starts later) | 0.67 | +0.03 |
| Secondary | XIC buy and hold | 0.56 | n/a (starts later) | 0.69 | +0.13 |

**Primary panel.** All 16 training windows start on 2005-12-30. Testing runs from 2011-01-05 to 2026-12-24, and later training windows also contain earlier testing years. Held fixed throughout, 30 of 30 lookbacks had a higher Sharpe ratio in the testing years, by +0.21 on average. Nothing is chosen there, so that is the calendar. The yearly choice changed by +0.10, which is -0.11 relative to the fixed rules. That is how much its lead over them shrank, not a sign that it fell behind: the lead was +0.28 in training and +0.17 in testing. 2008 and 2009 are in every training window, 19% of the average window, and in no testing year. Leaving them out closes 84% of the gap for XIC, 68% for the fixed rules and 51% for the yearly choice.

**Secondary panel.** All 10 training windows start on 2012-01-26. Testing runs from 2017-02-02 to 2026-12-24, and later training windows also contain earlier testing years. Held fixed throughout, 17 of 30 lookbacks had a higher Sharpe ratio in the testing years, by +0.03 on average. Nothing is chosen there, so that is the calendar. The yearly choice changed by -0.24, which is -0.27 relative to the fixed rules. That is how much its lead over them shrank, not a sign that it fell behind: the lead was +0.35 in training and +0.08 in testing.

Out-of-sample beating in-sample can be a sign of a bug, such as a choice that uses later data. This
was checked. Separate code reproduced every yearly choice and the out-of-sample result, and a test
confirms that changing later returns never changes an earlier choice. The rise also appears in rules
where nothing is chosen, where that kind of bug is impossible. What 2008-09 does not explain is
small beside the uncertainty: the out-of-sample Sharpe ratio on the primary panel is 0.76 with a
95% interval of 0.30 to 1.23, after costs.

Sharpe ratios in the table are before costs. In-sample figures average the training windows.

## Is it better than holding XIC?

| Panel | Execution | CAGR | Sharpe | Sharpe minus XIC's | Difference | p-value (no better than XIC) |
| --- | --- | --- | --- | --- | --- | --- |
| Primary | next_close (governs) | 8.4% (4.0% to 13.2%) | 0.76 (0.30 to 1.23) | +0.18 (-0.21 to +0.53) | not distinguishable from zero in this sample | 0.141 |
| Primary | same_close (not achievable, comparison only) | 8.2% (3.5% to 13.0%) | 0.75 (0.24 to 1.23) | +0.17 (-0.23 to +0.52) | not distinguishable from zero in this sample | 0.166 |
| Secondary | next_close (governs) | 8.6% (2.8% to 14.9%) | 0.71 (0.12 to 1.31) | +0.03 (-0.56 to +0.49) | not distinguishable from zero in this sample | 0.404 |
| Secondary | same_close (not achievable, comparison only) | 9.4% (3.7% to 15.9%) | 0.80 (0.21 to 1.41) | +0.12 (-0.40 to +0.53) | not distinguishable from zero in this sample | 0.251 |

Out-of-sample and after costs, with 95% bootstrap intervals.

## Overfitting and luck

| Panel | Execution | PBO | Splits | Best past setting: past Sharpe | Same setting: Sharpe on the other half |
| --- | --- | --- | --- | --- | --- |
| Primary | next_close (governs) | 0.21 | 12,870 | 0.79 | 0.63 |
| Primary | same_close (not achievable, comparison only) | 0.10 | 12,870 | 0.84 | 0.73 |
| Secondary | next_close (governs) | 0.25 | 12,870 | 0.96 | 0.76 |
| Secondary | same_close (not achievable, comparison only) | 0.15 | 12,870 | 1.00 | 0.85 |

| Panel | Execution | Measure | Best lookback | Its Sharpe | Expected from luck | Trials (N) | Result |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Primary | next_close (governs) | DSR vs benchmark (counts) | 80 days | 0.02 | 0.27 | 120 | 0.12 |
| Primary | next_close (governs) | DSR vs cash (shown only) | 80 days | 0.78 | 0.35 | 120 | 0.97 |
| Primary | same_close (not achievable, comparison only) | DSR vs benchmark (counts) | 80 days | 0.06 | 0.27 | 120 | 0.16 |
| Primary | same_close (not achievable, comparison only) | DSR vs cash (shown only) | 80 days | 0.83 | 0.35 | 120 | 0.98 |
| Secondary | next_close (governs) | DSR vs benchmark (counts) | 80 days | -0.08 | 0.32 | 120 | 0.07 |
| Secondary | next_close (governs) | DSR vs cash (shown only) | 80 days | 0.93 | 0.34 | 120 | 0.99 |
| Secondary | same_close (not achievable, comparison only) | DSR vs benchmark (counts) | 80 days | -0.04 | 0.32 | 120 | 0.09 |
| Secondary | same_close (not achievable, comparison only) | DSR vs cash (shown only) | 80 days | 0.99 | 0.34 | 120 | 0.99 |

**Why DSR vs cash can pass while the strategy fails:** it only asks whether the rule beat cash, and a rule that often holds XIC does that whenever XIC rises. DSR vs benchmark asks whether it earned more than XIC, which is the question here. That version does not credit lower risk; the bootstrap test, which compares Sharpe ratios, does.

Every configuration ever evaluated is counted in an append-only file, which is checked against its own git history. **A higher count lowers the Deflated Sharpe Ratio**, because the best of many tries looks good by luck alone. The trials here are close variants of one rule, not independent ones, so counting them all is cautious.

## All metrics and every yearly choice

### Primary panel

| Sample | Portfolio | Costs | CAGR | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Months ahead of XIC | Turnover a year | Costs a year |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| In-sample | Strategy | Gross | 9.24% | 11.2% | 0.70 | 0.98 | -20.1% | 0.46 | 40% | 2.80x | 0.0 bp |
| In-sample | XIC buy and hold | Gross | 5.67% | 18.2% | 0.31 | 0.41 | -48.2% | 0.12 | n/a | 0.09x | 0.0 bp |
| Out-of-sample | Strategy | Gross | 8.73% | 9.0% | 0.80 | 1.11 | -13.0% | 0.67 | 40% | 2.76x | 0.0 bp |
| Out-of-sample | XIC buy and hold | Gross | 9.35% | 14.4% | 0.58 | 0.80 | -37.2% | 0.25 | n/a | 0.06x | 0.0 bp |
| Out-of-sample | Equal-weight sectors | Gross | 8.47% | 18.7% | 0.44 | 0.61 | -47.5% | 0.18 | 43% | 0.48x | 0.0 bp |
| In-sample | Strategy | Net | 8.93% | 11.2% | 0.67 | 0.94 | -20.5% | 0.44 | 44% | 2.80x | 28.0 bp |
| In-sample | XIC buy and hold | Net | 5.66% | 18.2% | 0.30 | 0.41 | -48.2% | 0.12 | n/a | 0.09x | 0.9 bp |
| Out-of-sample | Strategy | Net | 8.43% | 9.0% | 0.76 | 1.06 | -13.6% | 0.62 | 43% | 2.76x | 27.6 bp |
| Out-of-sample | XIC buy and hold | Net | 9.34% | 14.4% | 0.58 | 0.80 | -37.2% | 0.25 | n/a | 0.06x | 0.6 bp |
| Out-of-sample | Equal-weight sectors | Net | 8.42% | 18.7% | 0.44 | 0.60 | -47.7% | 0.18 | 43% | 0.48x | 4.8 bp |

| Chosen at the close of | Held to | Lookback | Sharpe before | XIC before | Sharpe after | XIC after |
| --- | --- | --- | --- | --- | --- | --- |
| 2010-12-31 | 2011-12-30 | 90 days | 0.67 | 0.27 | -0.04 | -0.48 |
| 2011-12-30 | 2012-12-31 | 90 days | 0.58 | 0.16 | -0.24 | 0.55 |
| 2012-12-31 | 2013-12-31 | 70 days | 0.57 | 0.19 | 0.54 | 1.15 |
| 2013-12-31 | 2014-12-31 | 70 days | 0.57 | 0.25 | 1.50 | 0.98 |
| 2014-12-31 | 2015-12-31 | 70 days | 0.62 | 0.29 | 0.40 | -0.61 |
| 2015-12-31 | 2016-12-30 | 70 days | 0.60 | 0.22 | 2.11 | 1.54 |
| 2016-12-30 | 2017-12-29 | 70 days | 0.71 | 0.30 | 1.49 | 1.16 |
| 2017-12-29 | 2018-12-31 | 70 days | 0.74 | 0.33 | 0.29 | -0.97 |
| 2018-12-31 | 2019-12-31 | 70 days | 0.72 | 0.26 | 1.22 | 2.62 |
| 2019-12-31 | 2020-12-31 | 70 days | 0.73 | 0.34 | 0.23 | 0.31 |
| 2020-12-31 | 2021-12-31 | 60 days | 0.71 | 0.32 | 1.38 | 2.18 |
| 2021-12-31 | 2022-12-30 | 60 days | 0.75 | 0.39 | -0.43 | -0.40 |
| 2022-12-30 | 2023-12-29 | 70 days | 0.68 | 0.35 | -0.22 | 0.62 |
| 2023-12-29 | 2024-12-31 | 70 days | 0.63 | 0.36 | 1.26 | 1.52 |
| 2024-12-31 | 2025-12-31 | 80 days | 0.67 | 0.39 | 2.51 | 1.82 |
| 2025-12-31 | 2026-12-24 | 80 days | 0.77 | 0.45 | 0.91 | 0.84 |

### Secondary panel

| Sample | Portfolio | Costs | CAGR | Volatility | Sharpe | Sortino | Max drawdown | Calmar | Months ahead of XIC | Turnover a year | Costs a year |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| In-sample | Strategy | Gross | 9.05% | 8.1% | 0.99 | 1.39 | -9.7% | 0.94 | 42% | 2.53x | 0.0 bp |
| In-sample | XIC buy and hold | Gross | 7.70% | 13.1% | 0.56 | 0.76 | -31.0% | 0.26 | n/a | 0.12x | 0.0 bp |
| Out-of-sample | Strategy | Gross | 8.93% | 9.2% | 0.75 | 1.03 | -15.4% | 0.58 | 39% | 3.44x | 0.0 bp |
| Out-of-sample | XIC buy and hold | Gross | 11.99% | 15.2% | 0.69 | 0.93 | -37.2% | 0.32 | n/a | 0.10x | 0.0 bp |
| Out-of-sample | Equal-weight sectors | Gross | 13.48% | 17.0% | 0.71 | 0.97 | -42.6% | 0.32 | 47% | 0.53x | 0.0 bp |
| In-sample | Strategy | Net | 8.78% | 8.1% | 0.95 | 1.34 | -9.8% | 0.89 | 44% | 2.53x | 25.3 bp |
| In-sample | XIC buy and hold | Net | 7.69% | 13.1% | 0.55 | 0.76 | -31.0% | 0.26 | n/a | 0.12x | 1.2 bp |
| Out-of-sample | Strategy | Net | 8.55% | 9.2% | 0.71 | 0.98 | -16.5% | 0.52 | 41% | 3.44x | 34.4 bp |
| Out-of-sample | XIC buy and hold | Net | 11.98% | 15.2% | 0.69 | 0.93 | -37.2% | 0.32 | n/a | 0.10x | 1.0 bp |
| Out-of-sample | Equal-weight sectors | Net | 13.42% | 17.0% | 0.71 | 0.97 | -42.6% | 0.32 | 47% | 0.53x | 5.3 bp |

| Chosen at the close of | Held to | Lookback | Sharpe before | XIC before | Sharpe after | XIC after |
| --- | --- | --- | --- | --- | --- | --- |
| 2017-01-31 | 2018-01-31 | 70 days | 1.07 | 0.58 | 1.13 | 0.84 |
| 2018-01-31 | 2019-01-31 | 70 days | 1.07 | 0.60 | 0.62 | -0.04 |
| 2019-01-31 | 2020-01-31 | 70 days | 1.02 | 0.51 | 1.43 | 1.83 |
| 2020-01-31 | 2021-01-29 | 70 days | 1.07 | 0.61 | 0.08 | 0.26 |
| 2021-01-29 | 2022-01-31 | 50 days | 0.97 | 0.46 | 0.97 | 2.13 |
| 2022-01-31 | 2023-01-31 | 60 days | 0.97 | 0.58 | -0.38 | 0.03 |
| 2023-01-31 | 2024-01-31 | 70 days | 0.89 | 0.52 | -0.93 | 0.04 |
| 2024-01-31 | 2025-01-31 | 70 days | 0.72 | 0.49 | 1.54 | 1.78 |
| 2025-01-31 | 2026-01-30 | 80 days | 0.82 | 0.56 | 2.21 | 1.63 |
| 2026-01-30 | 2026-12-24 | 80 days | 0.94 | 0.64 | 0.94 | 0.85 |

Returns are daily and include distributions. CAGR uses calendar time. Volatility, Sharpe and Sortino are annualized with the square root of 252. The risk-free rate is the Bank of Canada overnight target divided by 252, which approximates overnight compounding; cash earns it too. Turnover adds up absolute weight changes, including the first purchase. *Months ahead of XIC* is the share of full calendar months with a higher return than XIC.

## Every variant, after costs

| Lookback | Primary: Sharpe | Primary: CAGR | Primary: switches a year | Primary: turnover a year | Secondary: Sharpe | Secondary: CAGR | Secondary: switches a year | Secondary: turnover a year |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10 days | 0.29 | 4.6% | 5.7 | 5.8 | 0.49 | 5.8% | 5.8 | 5.8 |
| 20 days | 0.30 | 4.8% | 5.1 | 5.1 | 0.44 | 5.4% | 5.3 | 5.4 |
| 30 days | 0.34 | 5.1% | 4.7 | 4.8 | 0.51 | 6.1% | 4.4 | 4.4 |
| 40 days | 0.48 | 6.6% | 4.3 | 4.4 | 0.61 | 7.0% | 4.4 | 4.4 |
| 50 days | 0.56 | 7.5% | 3.9 | 3.9 | 0.80 | 8.7% | 3.7 | 3.8 |
| 60 days | 0.71 | 8.9% | 3.2 | 3.2 | 0.83 | 8.8% | 3.3 | 3.4 |
| 70 days | 0.77 | 9.6% | 2.6 | 2.7 | 0.91 | 9.8% | 2.5 | 2.5 |
| 80 days | 0.78 | 9.7% | 2.5 | 2.6 | 0.93 | 10.1% | 2.3 | 2.4 |
| 90 days | 0.71 | 9.1% | 2.3 | 2.4 | 0.80 | 8.8% | 2.1 | 2.1 |
| 100 days | 0.63 | 8.0% | 2.5 | 2.6 | 0.69 | 7.8% | 2.3 | 2.4 |
| 110 days | 0.69 | 8.9% | 2.0 | 2.0 | 0.78 | 8.9% | 1.7 | 1.7 |
| 120 days | 0.64 | 8.4% | 2.0 | 2.0 | 0.71 | 8.3% | 1.7 | 1.7 |
| 130 days | 0.61 | 8.1% | 1.9 | 1.9 | 0.69 | 8.2% | 1.7 | 1.7 |
| 140 days | 0.58 | 7.7% | 2.0 | 2.0 | 0.65 | 7.7% | 1.7 | 1.7 |
| 150 days | 0.55 | 7.5% | 1.8 | 1.8 | 0.69 | 8.0% | 1.5 | 1.6 |
| 160 days | 0.57 | 7.7% | 1.7 | 1.7 | 0.70 | 8.2% | 1.5 | 1.6 |
| 170 days | 0.54 | 7.4% | 1.8 | 1.8 | 0.66 | 7.8% | 1.7 | 1.7 |
| 180 days | 0.50 | 6.9% | 1.8 | 1.9 | 0.66 | 7.9% | 1.7 | 1.8 |
| 190 days | 0.49 | 6.9% | 1.6 | 1.7 | 0.67 | 8.0% | 1.7 | 1.7 |
| 200 days | 0.50 | 7.0% | 1.6 | 1.7 | 0.68 | 8.2% | 1.7 | 1.7 |
| 210 days | 0.51 | 7.2% | 1.4 | 1.5 | 0.70 | 8.4% | 1.4 | 1.4 |
| 220 days | 0.43 | 6.2% | 1.5 | 1.6 | 0.57 | 7.1% | 1.5 | 1.5 |
| 230 days | 0.43 | 6.2% | 1.4 | 1.5 | 0.57 | 7.1% | 1.4 | 1.4 |
| 240 days | 0.44 | 6.3% | 1.5 | 1.6 | 0.60 | 7.4% | 1.4 | 1.4 |
| 250 days | 0.52 | 7.2% | 1.3 | 1.4 | 0.65 | 8.0% | 1.3 | 1.3 |
| 260 days | 0.53 | 7.4% | 1.1 | 1.2 | 0.69 | 8.4% | 1.0 | 1.0 |
| 270 days | 0.53 | 7.4% | 1.1 | 1.2 | 0.69 | 8.4% | 1.0 | 1.0 |
| 280 days | 0.37 | 5.8% | 1.1 | 1.2 | 0.45 | 6.6% | 1.0 | 1.0 |
| 290 days | 0.36 | 5.7% | 1.2 | 1.3 | 0.43 | 6.4% | 1.1 | 1.1 |
| 300 days | 0.35 | 5.6% | 1.2 | 1.3 | 0.43 | 6.3% | 1.1 | 1.1 |
<!-- /generated:strategy -->
