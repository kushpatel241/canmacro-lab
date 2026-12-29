# Canadian Macro Regime & Sector Response Lab

Which Canadian equity sectors have historically performed well under which macroeconomic
conditions, and does that relationship survive honest testing?

> **Not investment advice.** This is a research project. It covers sector ETFs only and
> recommends nothing.

**Status: Phase 7 of 8 (live paper portfolio) is built. Its rule is fixed
and its [backtest and prediction](data/live_backtest.md) are published. The live record has not started.** The data checks are in
[data/verification.md](data/verification.md), the regime and event results in
[data/regimes_and_events.md](data/regimes_and_events.md), the two reference portfolios in
[data/reference_portfolios.md](data/reference_portfolios.md), and the first strategy test in
[data/strategy_tests.md](data/strategy_tests.md).

## Main result so far

**At this sample size, effects of a plausible magnitude are undetectable.** To be found 80% of the
time, a sector would have to beat or trail XIC by 0.80% to 3.62% a month, depending on the sector
and regime. Compounded, that is 10% to 53% a year.

Of the 12 regime results in the primary panel, none is distinguishable from zero when the sector is
bought at the signal day's close. **One is when it is bought at the next day's close, the execution
mode that governs:** materials in Growth-/Inflation+, +2.49% a month (95% interval +0.10 to +5.17,
40 months). Luck alone would produce about 0.6 in 12, the interval barely excludes zero, and moving
the purchase by one day is enough to make the result appear or disappear. It is not treated as a
finding.

This does not show that regimes have no effect on sectors. It shows that 21 years of data are too
few to tell, one sector and regime at a time. A single joint test across all sectors and regimes is
more sensitive, and it does not reject "no sector's excess return depends on the regime" either (p =
0.68, or 0.53 with next-day execution). It would usually find effects of about 0.5% a month (7% a
year) if they were spread across sectors. An effect confined to a volatile sector, such as energy,
would have to be larger.

## Finding: the best past setting looked better than it was

The example strategy holds XIC when its price is above a moving average, and otherwise holds cash.
Each year it switches to whichever of 30 average lengths has worked best so far. In the years used to
choose, that pick was well ahead of an average setting left alone. In the years that followed, the
lead shrank:

| Panel | Lead in the years used to choose | Lead in the years after | 95% interval, years after |
|---|---|---|---|
| Primary | 0.28 | 0.17 | -0.03 to +0.36 |
| Secondary | 0.35 | 0.08 | -0.17 to +0.33 |

Leads are in Sharpe ratio, before costs. Neither later lead is distinguishable from zero in this
sample. **The pick did not do worse than an average setting.** The lesson is that a good past result,
picked from many, overstated what came next. Part of that is automatic, since the best of 30 always
looks better than the average of 30.

## What this project does not claim

- It does not predict returns or recommend trades.
- It does not establish how sectors behave in a given regime. The main sample has two Canadian
  recessions and one complete cycle, so regime results are **indicative, not established**.
- It does not use true point-in-time data. Publication lags approximate release delays,
  but later revisions are still present in the history.
- A historical relationship is not evidence that it will persist. Failures are reported
  next to averages.

## Set up

Requires Python 3.12 or later.

```
python -m venv .venv
.venv/Scripts/activate        # Windows; use `source .venv/bin/activate` elsewhere
pip install -r requirements.txt
pip install --no-deps -e .
```

Copy `.env.example` to `.env` and add a free [EIA API key](https://www.eia.gov/opendata/register.php). The
daily news summary (section 12) needs an Anthropic API key too: create one at
[console.anthropic.com](https://console.anthropic.com) and set `ANTHROPIC_API_KEY` in `.env`
locally, or as the `ANTHROPIC_API_KEY` repository secret for the GitHub Actions job. Then run
the checks:

```
ruff check .
mypy --strict src scripts tests
pytest
```

Then check the data against its sources:

```
python scripts/refresh_data.py              # archive new vintages
python scripts/verify_series.py             # check every series and anchor
python scripts/validate_equity_series.py    # check the price provider
python scripts/run_study.py                 # sector responses and reference portfolios, under a minute
python scripts/run_strategy_tests.py        # the strategy tests; adds any new configuration to the trial registry
python scripts/export_lab_series.py         # returns for the strategy builder; the daily file stays on this computer
streamlit run src/canmacro/app/main.py      # open the app, which reads the saved results
```

## Configuration

| File | Contents |
|---|---|
| `config/series.yaml` | Data series, publication lags and revision behaviour |
| `config/regimes.yaml` | Growth/inflation regime definitions, and the 1986 check |
| `config/events.yaml` | Event triggers and their mechanisms |
| `config/sectors.yaml` | Sector ETFs, study panels, mechanism library and price provider |
| `config/costs.yaml` | Costs, return conventions and random seed |
| `config/validation.yaml` | Settings and pass marks for the strategy tests |
| `config/actions.yaml` | Unit splits and distributions published by the issuer |
| `config/corrections.yaml` | Known errors in provider prices, with evidence and fix |
| `config/providers.yaml` | Review of each source's terms; unreviewed sources are refused |
| `config/announcements.yaml` | Bank of Canada rate announcement dates |
| `config/cycles.yaml` | Canadian recession dates |
| `config/news.yaml` | News feeds, keyword-to-driver tagging, and the LLM summary's guardrails |

Publication lags count from the end of the reference period: CPI 30 days, unemployment 15,
GZ spread and excess bond premium 20, WTI 8, other market prices 0. WTI is
not 0 because the EIA posts its daily prices once a week. Default costs are 10 basis points per
unit of one-way turnover and 1.0% a year to borrow for shorts.

## Data sources

Bank of Canada, Statistics Canada, the Federal Reserve Board, the US Treasury, the US Energy
Information Administration, and Yahoo Finance through yfinance.
[DATA_TERMS.md](DATA_TERMS.md) lists the terms for each.

### How much history there is

Results are reported on two panels, to December 2026:

| Panel | Funds | From | Years | Canadian recessions | Full cycles |
|---|---|---|---|---|---|
| **Primary** | XIC, XFN, XEG, XMA | 2005-12-28 | 21.0 | 2 | 1 |
| **Secondary**, a robustness check | The same plus XUT | 2012-01-24 | 14.9 | 1 | 0 |

XIC is the benchmark; the others hold financials, energy, materials and utilities. A full cycle
runs from one peak to the next, or one trough to the next.

A third panel is possible but has not been built: financials and energy only, from 2001-03-29
(25.7 years). It has the same two recessions, but adds the Bank of Canada's cuts from 5.00% to
2.00% in 2001 and 2002, the rise to 3.25% and the return to 2.00% in 2004. That would mainly help
the question of how sensitive financials are to interest rates.

### Joined series

- **USD/CAD** uses the Bank of Canada's noon rate until 2016-12-30 and its daily average from
  2017-01-03. The Bank [replaced one with the other](https://www.bankofcanada.ca/2016/12/bank-canada-announces-details-forthcoming-changes/)
  in 2017. On the 82 days when both exist, they differ by 0.01% on average. The noon rate is one
  moment and the newer rate is a day's average, so daily volatility is not strictly comparable
  across the join.
- **The policy rate** comes from Statistics Canada's copy of the same series from March 1999, and
  from the Bank itself from 2009-04-21. The two agree on all 4,597 shared days. Earlier values
  exist but are left out: until 1996 the target moved almost daily inside an operating band.

### ETF prices

Prices come through a provider interface, so the source can be replaced without changing
anything downstream. The only provider built so far is **yfinance, an unofficial client.
Yahoo's terms restrict automated access.** Prices are adjusted for distributions (total return),
cached for 20 hours and never committed.

`scripts/validate_equity_series.py` checks them in two ways:

1. **Hard gate.** Every split Yahoo reports must match the issuer's published record. The script
   also tests whether Yahoo applied each one: the TSX quotes in whole cents, so adjusted prices
   fall off the cent grid. For the core funds, the last year of cash distributions must match too.
2. **Soft check.** Returns are compared with the issuer's published returns. Those are based on
   net asset value (NAV) while trades happen at market price, so a gap is expected. Each gap must
   be under 0.5 points a year and explained, or the check fails.

**Yahoo needed five corrections.** At some year-ends a fund pays a distribution in new units and
merges them back at once. Holders keep the same units at the same value, but Yahoo recorded a
split and lowered later returns. This affected XIC (2021), XRE (2021) and XIT (2020, 2021 and
2024). Yahoo lists the same kind of event for XUT and XST but never applied it to their prices,
so those need no correction. `config/corrections.yaml` holds the evidence for each one.

**The premium or discount to NAV was not measured.** That needs daily NAV data, and no source was
found whose terms allow collecting it. Gaps are instead explained by elimination: an error inside
a window must also appear in every longer window ending on the same day. This cannot detect
small errors in the longest window. For ten years, that means a total below roughly half a percent.

**How the issuer's returns were obtained.** An AI assistant opened RBC Global Asset Management's
five product pages in a browser on 2026-12-28 and copied twenty published 1, 3, 5 and 10-year
returns as of 2026-11-30. No code here fetches them. RBC's terms restrict reproducing its
material without consent, so the figures are not in this repository; see
[DATA_TERMS.md](DATA_TERMS.md).

To repeat the check, read the returns from the product pages linked in
[data/verification.md](data/verification.md) and save them as
`data/reference/issuer_returns.local.json`, which git ignores. Without that file the check stops
with an error; it never passes silently. The format, with an invented number, is:

```
{"as_of": "2026-11-30", "captured": "2026-12-28",
 "funds": {"XIC.TO": {"source_url": "https://...", "returns": {"1": 9.9}}}}
```

## Regimes and events

**Regimes.** At each month-end, a growth score and an inflation score are computed from what had
been published by then. The sign of each gives four regimes.

- Growth averages four parts: the 10-year minus 2-year Canadian yield, the 3-month change in
  unemployment (reversed), the 6-month change in WTI in dollars, and the GZ credit spread
  (reversed).
- Inflation averages two parts: CPI year over year, and the 6-month change in that rate.
- Each part is a z-score against its own history from January 2001 to that month, never the full
  sample. All parts share that start because it is the first month in which all of them exist.
  Using history back to 1986 where it exists would change 13% of months.
- The first reading is December 2005, after 60 months of history. No smoothing is applied.

**Events.** `config/events.yaml` defines ten. An event is dated to the first trading day on which
it was known. Apart from rate changes, a condition must have been false for 20 trading days, or
one monthly release, before it can count again. This stops a value hovering around its threshold
from counting many times.

**Returns.** Positions start at the close of the day the regime or event was known. Regimes are
followed for one month, and events for 1, 3, 6 and 12. "Excess" means minus XIC.

### How to read the results

- Every estimate has a 95% confidence interval from a stationary block bootstrap: 10,000
  resamples, seed 42. If the interval for the mean excess return spans zero, the result is
  labelled "not distinguishable from zero in this sample".
- The intervals are slightly optimistic. In simulations with a known answer, they contained it
  91-96% of the time instead of 95%, with the lowest figures where return windows overlap. Intervals
  that are too narrow exclude zero too easily, so this makes the null result conservative: correct
  ones would be at least as likely to span zero. The few results that do exclude zero are weaker
  than they look.
- Every event shows two counts. **Raw** is the number of episodes. **Effective** is how many have
  return windows that do not overlap. The 66 oil surges in the primary panel are 46 separate
  observations at three months, 29 at six and 16 at twelve. Intervals use the effective count.
- Fewer than five separate episodes get no interval. Minimum and maximum never do, because
  resampling cannot estimate extremes.
- Each regime shows its months in both panels, a warning below 24, and the smallest monthly gap
  from XIC that it would detect 80% of the time at 95% confidence.
- Both panels are shown side by side and never averaged. A result is unstable if the sign
  differs, or if either estimate falls outside the other's interval. The secondary panel sits
  inside the primary, so agreement is not independent confirmation. Wide intervals also make
  agreement easy, so "stable" does not mean "real".
- Many results are tested at once, and about 1 in 20 would look real by luck. The report counts
  them.

### All sectors together

Two pooled regressions of monthly excess returns sit beside the separate results:

- **Pooled model.** Regime indicators with sector fixed effects. It gives all sectors one shared
  response, so it shows only whether the *average* sector beats XIC in a regime. Opposite responses
  cancel, so a null here does not mean that sectors ignore the regime.
- **Joint test.** Each sector may respond in its own way, and one test asks whether any of them
  depends on the regime. This is the one that bears on the project's question.

Standard errors are clustered by month. There are 251 months in the primary panel and 178 in the
secondary, which is enough. An interval clustered by month and sector is shown beside it as a
conservative sensitivity, labelled unreliable: three or four sectors are far fewer clusters than the
method needs. It decides nothing.

The joint test is slightly liberal. On simulated data with no effect it wrongly rejected 6%
(primary) and 8% (secondary) of the time, against 5% intended. **This makes the null more
convincing, not less:** a test that rejects too easily and still does not reject is stronger
evidence than a correctly sized one would be. It does not add power, though. Effects smaller than
the detectable size would still usually be missed.

### Does the 2001 starting point matter?

As a check, the regime scores were recomputed with history from 1986. This moved 34 of 252 months to
another regime and added no return observations. One of 28 conclusions changed: financials in
Growth+/Inflation- on the secondary panel, the only regime result that had excluded zero, no longer
does. The joint tests are still not rejected. [PREREGISTRATION.md](PREREGISTRATION.md) records what
was fixed in advance and what was added after the first results.

## Backtest engine

- **Timing.** Weights use what was known at a day's close. `execution_timing` in
  `config/costs.yaml` sets when they are traded:
  - `next_close` trades at the next day's close and governs every result. It is the only mode
    accepted for price signals such as moving averages, RSI and momentum, because those are computed
    from the close itself.
  - `same_close` assumes execution in the closing auction on the signal date. It is permitted only
    for macro signals, and is always labelled.
- **Why macro signals also default to `next_close`.** Most regime inputs are published well before
  the month-end close: CPI after 30 days, the credit spread after 20, unemployment after 15, oil
  after 8. The exception is the term spread, which uses the month-end day's own bond yields. Using
  the previous day's yields instead would change 1 of 252 regime readings (October 2018).
- **Both modes are reported for every headline backtest**, over the same days. For equal-weight
  sectors, `same_close` adds 0.07 points a year on the primary panel and 0.08 on the secondary. For
  XIC bought and held there is no difference. The regime and event tables measure returns from the
  signal day's close; waiting a day changes 1 of 28 regime conclusions and 1 of 280 for events.
- **Rebalancing.** Monthly, at the close of the first trading day under `next_close`, or at the
  previous close under `same_close`. Weights drift in between.
- **Weights** must add up to 1 with cash, within 1e-8. Gross exposure above 100% is refused, not
  scaled down.
- **Costs.** 10 basis points per unit of one-way turnover, including the first purchase, and 1.0% a
  year on the value of short positions. Gross and net results always appear together.
- **Cash** earns the Bank of Canada overnight target divided by 252, which approximates overnight
  compounding. Cash raised by shorting earns nothing by default, as in most retail accounts.
  `short_rebate_share` can raise that, up to the full rate an institution might get, which flatters
  strategies that short. No portfolio here shorts yet.
- **Metrics.** Volatility, Sharpe and Sortino are annualized with the square root of 252. CAGR uses
  calendar time. Maximum drawdown is measured on the net series. Hit rate is the share of full
  calendar months with a higher net return than XIC.

Every strategy is compared with XIC bought and held, and with the panel's sectors in equal weights.
`scripts/validate_equity_series.py` checks that the engine's XIC returns over 1, 3, 5 and 10 years
are within 0.3 points a year of the issuer's published figures, which may not be reproduced here.

## Honest testing

Every strategy goes through four tests. It must pass all three marks below, on each panel, or it is
shown as failing.

| Test | What it asks | Pass mark |
|---|---|---|
| Walk-forward with bootstrap | Is the out-of-sample Sharpe ratio, after costs, better than XIC's? | p < 0.05 |
| Probability of Backtest Overfitting | How often does the best past setting land in the bottom half afterwards? | below 0.05; "likely overfit" from 0.5 |
| Deflated Sharpe Ratio against XIC | Could the best of this many tries beat XIC's return by this much through luck? | above 0.95 |

- **Walk-forward.** At least 60 months of training, expanding by a year at a time. Settings are
  chosen on training data only, and switching between them pays trading costs.
- **PBO.** 16 blocks, so 12,870 splits. The source paper prints 12,780, which is a misprint.
- **Deflated Sharpe.** Both formulas were checked against the source paper, and the tests reproduce
  its worked example. The number of trials is read from `data/trials.parquet`, where every
  configuration ever evaluated is recorded. The version that counts is measured on returns above
  XIC's. The version against cash is still shown. A test compares every committed version of that file with
  the one before, and fails if a row was changed or removed.
- **Bootstrap.** 10,000 resamples of whole blocks of days, keeping the strategy and XIC together.

**The test suite is not infallible.** Two faults were found by running the app and looking at its
output while every test was passing. For strategies that are rarely invested, some bootstrap
resamples held no invested day, had no Sharpe ratio, and dropped out of the result, which could make
the p-value too low. An exposure chart also magnified rounding errors until a constant position looked
like constant trading. Both are fixed and now have tests. No registered result was affected.

**Read the two comparisons with XIC together.** The Deflated Sharpe against XIC looks at return only,
so it gives no credit for taking less risk. The bootstrap compares Sharpe ratios, so it does. A rule
that is sometimes in cash cannot be judged fairly on either one alone.

**First result.** XIC held only when above its moving average, with 30 lookbacks on two panels in
two execution modes: 120 trials. The rule and the pass marks were committed before it was run.

| Panel | In-sample Sharpe | Out-of-sample | After costs | XIC, same days | p-value | PBO | DSR vs benchmark | DSR vs cash | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| Primary | 0.70 | 0.80 | 0.76 | 0.58 | 0.14 | 0.21 | 0.12 | 0.97 | fails 3 of 3 |
| Secondary | 0.99 | 0.75 | 0.71 | 0.69 | 0.40 | 0.25 | 0.07 | 0.99 | fails 3 of 3 |

It is not shown to beat holding XIC on either panel. **The two Deflated Sharpe columns are worth
comparing.** Against cash the rule passes, because a rule that often holds XIC gains whenever XIC
rises. Against XIC it fails clearly. The benchmark version was added after the first results were
seen; PREREGISTRATION.md, section 6, gives the reason.

On the primary panel the out-of-sample Sharpe ratio is higher than the in-sample one. That comes
from the calendar, not from the rule: all 30 lookbacks did better in the testing years even when
held fixed. [data/strategy_tests.md](data/strategy_tests.md) has the breakdown, including how much of
it is due to 2008-09.

The p-value rests on
an average block length of 87 and 65 trading days; with fixed blocks of 1 to 63 days it stays
between 0.15 and 0.22 on the primary panel and between 0.40 and 0.47 on the secondary.

Trading at the signal day's own close, which this rule cannot do, would have changed its
out-of-sample CAGR after costs by -0.26 points on the primary panel and +0.88 on the secondary.
`next_close` governs.

## Which of our inputs revise

Some providers change past values after publishing them. A backtest that uses today's version
then knows things nobody knew at the time.

| Series | Past values change? | Basis | Effect on the historical backtest |
|---|---|---|---|
| Unemployment rate | **Yes** | [Documented](https://www150.statcan.gc.ca/n1/daily-quotidien/250124/dq250124a-eng.htm) | Hindsight in the growth factor. May 2020 was published as 13.7% and is now 14.2%. |
| GZ credit spread | **Yes** | Measured | Hindsight in the growth factor, measured below. |
| Excess bond premium | **Yes** | [Documented](https://www.federalreserve.gov/econres/notes/feds-notes/updating-the-recession-risk-and-the-excess-bond-premium-20161006.html) | None at present: no rule uses it. |
| CPI, not seasonally adjusted | No | [Documented](https://www23.statcan.gc.ca/imdb/p2SV.pl?Function=getSurvey&SDDS=2301): "never revised" | None beyond the publication lag. |
| Bank of Canada policy rate | No | An announced decision | None. Since 2022 the data shows each change one business day after its announcement. |
| USD/CAD, Canada yields, WTI, US term spread | Not expected | **No policy found** | Assumed none. The cache logs a warning if a past value changes. |
| ETF prices | **Yes**, by design | Adjusted for later distributions | Returns are unaffected, but past price levels are not the ones traded. |

Every series marked "Yes" except ETF prices carries `revises_retroactively: true`. Each download
is saved unmodified in `data/vintages/`, and loading it logs a warning. The live portfolio must
use only the version available on the signal date. Archiving began on 2026-12-28, so nothing
before that date is point-in-time.

## Known limitations

- **The sample is small, so regime results are indicative, not established.** The primary panel
  covers two Canadian recessions (2008-09 and 2020) and one complete cycle. The 2020 recession was
  a pandemic shock met with an unprecedented policy response, and may not generalize. The
  secondary panel has only the 2020 recession and no complete cycle.
- Point-in-time data is approximated, as described above.
- **The credit spread history is not point-in-time.** The Federal Reserve Board says the
  entire history of the excess bond premium (EBP) may revise each month. The historical
  backtest uses the latest version, so its regime classification benefits from hindsight that
  a real-time user would not have had. See the measurements below.
- **The unemployment history is not point-in-time either.** No archive of past versions was
  found, so its effect on past regimes has not been measured.
- Government of Canada yields start in January 2001, so expanding averages have little history
  behind them in the first years after that.
- **No direct measure of global or Chinese industrial activity.** The Dallas Fed index was dropped
  because its reuse terms are unclear and no rule used it. Oil stands in as a partial proxy for
  global demand, which matters most for materials.
- Cash distributions are checked one by one for the core funds' latest year only. The optional
  funds (XST, XIT, XRE) have no return comparison at all.
- Yahoo's XUT prices start in January 2012, nine months after the fund's inception.
- Sector ETFs carry survivorship and inception-date constraints.
- Rare events have few historical episodes, so their averages are weak evidence.
- Options are not modelled.

### How much the credit spread history has changed

Measured on 2026-12-28 by comparing the August 2022 version of the file, from the Internet
Archive, with the current one:

| | GZ spread | EBP |
|---|---|---|
| Average absolute change, 595 months | 0.039 points | 0.038 points |
| Largest change | 0.263 points (June 1980) | 0.250 points (July 1980) |
| Months where the sign changed, all history | 17 of 536 | 33 of 595 |
| Months where the sign changed, since 2001 | 1 of 259 | 17 of 259 |

For the GZ spread, "sign" means the sign of its expanding-window z-score, which is what the
growth factor uses. For the EBP it means the sign of the value itself. The GZ spread's
history was not stable either: it was restated between the April and June 2025 versions.
These figures cover revisions since August 2022 only, so they understate the total.

From 2026-12-28, each new version is saved unmodified in `data/vintages/ebp/`. The live
portfolio must use only the version available on the signal date.

## Strategy Lab

The Strategy Lab page tests a strategy you build:

- **Trigger:** a regime, an event, price above or below its 50 or 200-day average, RSI(14) above 70 or
  below 30, or 12-1 month momentum rank.
- **Response:** long, short or cash for each sector, or your own weights. Total exposure above 100% is
  refused, not scaled down.
- **While the trigger is off:** cash, XIC, or the same sectors held long.
- **Also:** a holding period and a transaction cost from 0 to 50 basis points.

Signals are read at the last close of each month and traded at the next day's close.

**There are two versions, and the page says which one is in use.** Their results differ.

| | Public app | Computer with the daily file |
|---|---|---|
| Returns | Monthly, from one trade day to the next | Daily |
| Moving average | 10 months, the usual monthly form of the 200-day rule ([Faber, 2007](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=962461)) | 50 or 200 days |
| RSI | Not offered: it needs daily prices | RSI(14) |
| Regimes, events, 12-1 month momentum | Same | Same |
| Execution | Next day's close | Next day's close, with the same day's close for comparison |
| Worst fall | Misses falls inside a month | Every day counts |

**Maximum drawdown is understated in the monthly version.** Holding all four sectors since 2012, it is -29%
in the monthly version and -43% in the daily one, because most of the 2020 crash happened inside a month.
The page says so on the drawdown chart and above the metrics table, and shows the daily figure beside the
monthly one for portfolios whose daily result is published. The value of that portfolio on trade days is the
same in both.

**The page can only answer "fails" or "not validated", never "passes".** A new strategy has no
registered trials of its own, so its Deflated Sharpe borrows the count of the trials on record. That
makes it a diagnostic, not a verdict. The page states which rule applies above each result:

| Strategy | What decides | Possible answers |
|---|---|---|
| Registered, run by a script | Bootstrap, PBO **and** Deflated Sharpe against XIC | fails, or passes all three |
| Built in a session | Bootstrap and PBO; the Deflated Sharpe is shown but does not decide | fails, or not validated |

The page shows the borrowed count and the session's count
separately. The visitor has also seen the whole history, so no part of it is a true test.

To get a verdict, download the session's file from the page and run:

```
python scripts/register_strategies.py strategies.json
```

The file holds every strategy tried in the session, not only the best one. The script registers all of
them, then judges each one and writes `data/lab_strategies.md`. The rules were fixed in
[PREREGISTRATION.md](PREREGISTRATION.md), sections 8 and 9, before any such strategy was run.

Trials from other sessions, or from before a page reload, are not in the file. The app cannot detect
that gap, so a count can still be too low.

## Deployment limitations

**No data calls from the app.** The app reads files saved in this project and never contacts a data
source. Scripts do all the downloading. A test imports every page and fails if any of them can reach
code that downloads. There are two reasons:

- **Licensing.** Yahoo's terms prohibit automated access and redistribution without permission. A
  public app fetching prices for its visitors would be a much larger use than one script run by the
  project owner.
- **Performance.** No page ever waits for the network, and a cold start is no slower than any other.

**The public strategy builder uses monthly returns.** Daily returns rebuild Yahoo's adjusted price
history, so they are kept out of this repository. `data/monthly/` holds one return a month for each
fund instead. [DATA_TERMS.md](DATA_TERMS.md) explains where that line is drawn and why.

Both files come from `scripts/export_lab_series.py`. They end on the same date as the saved study and are
refreshed together with it, by hand, so published findings never change without being reviewed.

**Trial counts.** Streamlit Community Cloud discards files when the app restarts. If
the app saved its own trials, the count would silently fall back and inflate the Deflated Sharpe
Ratio. So:

- `data/trials.parquet` in this repository is the only source of N for any reported result. Scripts
  add to it, and the change is committed.
- The app cannot write to it. The write function refuses whenever Streamlit is running, on a local
  computer too.
- The app counts what a visitor tries in "trials this session", which is **not persisted**. It
  resets when the app restarts and when the page is reloaded, and each visitor has their own.
- When that count would change a displayed Deflated Sharpe, both versions are shown. The registered
  N governs.

The session count therefore understates how much has really been tried. A strategy found by trying
many settings in the app has not passed anything until it is registered and rerun by a script.

## Live paper portfolio

One fixed rule is followed on paper, as a research experiment and not a recommendation. **The record does
not exist to show that the rule works. It exists to show whether a prediction made in advance holds up.**

**The rule**, in `config/live.yaml`: while the regime is Growth+ / Inflation+, hold energy (XEG) and
materials (XMA) in equal parts. Otherwise hold XIC. It was chosen because it tests this project's own
question, before its backtest was run. It cannot change once the record has started: a new rule means a new
record with a new start date.

**What the backtest found** ([full result](data/live_backtest.md)): the rule fails all three tests on both
panels.

| Panel | Sharpe minus XIC's, later months (95% interval) | p-value | PBO | DSR vs benchmark (N = 20) |
|---|---|---|---|---|
| Primary | -0.11 (-0.37 to +0.14) | 0.79 | 0.48 | 0.25 |
| Secondary | +0.03 (-0.33 to +0.37) | 0.40 | 0.19 | 0.31 |

Both differences are not distinguishable from zero in this sample. Over the whole primary panel the rule
earned 0.6% a year less than XIC after costs.

**What we therefore expect: the live record will track XIC within noise.** After 756 trading days, about
three years, the live portfolio should be worth between 0.76 and 1.46 times as much as XIC. That is the
95% range for chance alone.

- **If it holds,** a null result published in advance will have come true on data that did not exist yet. That
  is worth more than a good backtest, because nobody could fit it to the answer.
- **It is a weak test.** Over three years, only a true lead or shortfall of about 17% a year would be
  likely to break that range.
- **It may not be a test at all.** Outside its regime the rule holds XIC. If it has held anything else on
  fewer than 63 days, the answer is "not tested".

**Two sharper predictions** were added before the start, because that range can hardly be broken:

| Prediction | 95% interval | Judged | Not a test if |
|---|---|---|---|
| Share of days away from XIC | 3% to 56% of days | After 756 trading days, about January 2030 | More than 10% of days have no signal file |
| Tracking error against XIC, on days away from it | 10% to 21% a year, wider with fewer than 252 such days | After 252 trading days, about January 2028, or at day 504 or 756 if there are not yet 63 days away | There are never 63 days away |

- **The first can hardly fail either.** Regimes last for months: after 126 days, anything from 0% to 100% would
  be ordinary. It would catch a regime that is stuck on or off, and little else.
- **The second can fail.** The estimated chance that there are enough days away to judge it is 25% after 252
  trading days, 65% after 504 and 88% after 756.
- **Each is judged on its own.** Even if all three methods are right, there is about a 14% chance that at least one
  prediction fails.

**The choice of rule was not fully blind.** Its backtest had not been run, but this project had already published
both sectors' results in this regime.

How a backtest becomes a prediction was fixed before the run, in [PREREGISTRATION.md](PREREGISTRATION.md),
sections 10 and 11.

### How it runs

Each weekday after the close, the [daily job](.github/workflows/daily.yml):

1. Archives the series whose history is revised.
2. Fetches prices and macro data, and works out the signal from what was known that day. It uses the
   same code as the study and the backtest.
3. Writes `live/signals/YYYY-MM-DD.json`: the regime, the target weights, and a SHA-256 hash of every
   input. Values are not included, because some sources bar republishing them.
4. Adds the finished days to `live/ledger.csv`, after costs.
5. Commits and pushes. If any step fails, nothing is committed.

A signal is traded at the next trading day's close, and the portfolio rebalances on the first trading day of each month,
as in the backtest. So the first return belongs to the second trading day after the first signal.

| Ledger column | Meaning |
|---|---|
| `date` | The trading day the returns belong to |
| `target_weights` | The target last traded, which produced that day's returns |
| `portfolio_return`, `benchmark_return` | The rule and XIC, after costs |
| `portfolio_cumulative`, `benchmark_cumulative` | Value of 1 since the start |
| `backtest_return` | The same rule rerun on that day's data, revisions included. The gap to `portfolio_return` gives the tracking error, leaving out the opening day |

`scripts/prepare_live.py` publishes the backtest and the predictions. It refuses to run once a signal
exists, and a test checks that neither the rule nor any prediction has changed since the first one.

### How the live record is proven

- **When a signal was made.** The job commits each file the same evening. A commit date can be set by hand,
  so the independent check is GitHub's record of the run. Its number is in the file as `run_id`. GitHub
  keeps those records for a limited time.
- **No backfilling.** The script only accepts today's closing prices, and only after the close. It refuses to
  overwrite a file, and it refuses to write to `live/` outside GitHub Actions. If a day is missed, its
  file stays missing and the page says how many are.
- **No rewriting.** Rows are only added to the ledger. If later data would give another value for an old
  row, the job logs a warning and leaves the row alone. A test compares every committed version of
  the ledger and the signals with the one before.

What this cannot prove: that nobody ran the rule privately before the launch. The rule's own backtest is public
in the registry for that reason.

## News + LLM context layer

A News page reads Bank of Canada press releases and Statistics Canada's "The Daily" by RSS
(`feedparser`), tags each headline against the macro drivers already used by the regime and
event system with a deterministic keyword match (no ML -- the matched keyword is shown, so the
mapping is auditable), and once a day generates a short LLM summary of which drivers today's
headlines relate to. Only the headline, source, timestamp and URL are stored -- never article
text. Both feeds are reviewed in `config/providers.yaml`. **No commercial news feed is included,
by design.** Bank of Canada press releases and StatCan's "The Daily" are the macro news the
project's own drivers are built from, both already carry an open-licence terms review, and a
commercial feed would add colour at roughly equal terms risk. Two candidates (Financial Post,
CBC) were checked and excluded -- see `DATA_TERMS.md` for why, and for what a future addition
would need.

**News is contextual only. It feeds no trading signal.** Every backtest and the live record use
macro and price data exclusively. A news-driven signal would need its own separate
point-in-time backtest, which this project does not attempt.

**Guardrails.** The system prompt instructs the model to say only which macro drivers today's
headlines relate to and to restate the historical sector relationships already computed
elsewhere on the site -- never to forecast, predict, recommend, or use directional language
("will rise", "should buy", "expect", ...). A post-process blocklist check (`config/news.yaml`)
rejects any output that slips through, retries once, and falls back to a plain template with no
further model call if the second attempt also fails. `tests/test_news.py` proves the blocklist
catches a forecast-style response.

**Generated once a day, in the job only.** `scripts/generate_news.py` runs in the daily GitHub
Actions workflow, right after the trading signal, and commits `data/news/<date>.json` plus
`data/news/latest.json`. It is capped at 40 headlines a feed, 40 headlines into the model, and
`config/news.yaml`'s `max_output_tokens` (400) a call, with exponential backoff and jitter (max
5 attempts) and structured logging of every call (A9). The Streamlit app only ever reads the
committed file -- it makes no network or LLM call of its own (A1).

The provider is configurable (`config/news.yaml`'s `llm.provider`): Anthropic by default, or
OpenAI. Set `ANTHROPIC_API_KEY` (or `OPENAI_API_KEY`) the same way as `EIA_API_KEY` -- in `.env`
locally, as a repository secret for the GitHub Actions job.
