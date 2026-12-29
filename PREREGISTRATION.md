# Preregistration

What was fixed before looking at results, what was added afterwards, and why. Entries are only
ever added. Git commit times are the record, but this repository has not been published yet, so
until it is pushed they have no outside witness.

## 1. Fixed before any sector return was seen

| Definition | Value | First committed |
|---|---|---|
| Regime factors, their signs and equal weights | `config/regimes.yaml` | `8e96e71`, before any result |
| Ten event rules and four horizons | `config/events.yaml` | `8e96e71`, before any result |
| Two panels, never averaged | `config/sectors.yaml` | `8e96e71`, before any result |
| Regime scores start in January 2001, with 60 months before the first regime | `config/regimes.yaml` | `1583441`, with the first results |
| An event must be off for 20 trading days before it counts again | `config/events.yaml` | `1583441`, with the first results |

The last two were chosen before sector returns were computed, but they were committed together
with the results. Git therefore cannot prove the order for those two. They were accepted as they
stand on 2026-12-28 and will not be changed.

**Result:** no regime or event effect in the primary panel was distinguishable from zero. At this
sample size, effects of a plausible magnitude are undetectable.

## 2. Added after seeing that result

Both additions were made **because** the first result was null. Each was written down here, and
committed, before it was run on real returns.

### 2a. Regime scores measured from 1986

- **Reason.** In the first years, the expanding z-scores rest on little history. A longer
  baseline makes them better conditioned.
- **What changes.** `robustness_zscore_start: 1986-01-31`. Each input is scored against its own
  history from then, or from its first observation if later. Canadian bond yields start in 2001,
  so the term spread, one of the four growth inputs, does not change.
- **What does not change.** The 2001 start remains the main result. The first regime is still
  December 2005, so this adds no return observations. It only moves months between regimes.
- **Known beforehand.** It changes the regime in about 13% of months. Its effect on returns had
  not been looked at.
- **Reported.** Every conclusion that changes, in either direction. A result that appears only in
  this variant is not a finding.

### 2b. Pooled panel regressions

- **Reason.** Testing each sector and regime separately is a weak approach. Pooling can detect
  smaller effects.
- **Pooled model, as requested by the project owner.** Monthly sector excess returns on four regime
  indicators with sector fixed effects. Standard errors are clustered by month, and by month and
  sector. With three or four sectors, clustering by sector has only two or three degrees of
  freedom and is unreliable, so both are computed and **the wider interval is reported**.
- **What the pooled model cannot show.** It gives every sector the same response, so opposite
  responses cancel. A null in it says nothing about sectors responding differently.
- **Joint test, added for that reason.** One test of whether any sector's excess return depends on
  the regime, with each sector free to respond in its own way. Clustered by month. **This is the
  test that addresses the project's question.** It is judged at 5%, on each panel separately.
- **Detectable size.** Reported beside each. For the joint test it is the typical size of effect,
  across sectors and regimes, that would be detected 80% of the time.
- **Checked on invented data first.** Over 1,000 simulated samples for each panel with no effect,
  the joint test wrongly rejected in 6% (primary) and 8% (secondary), against 5% intended. With
  effects at the stated detectable size, it found them in 81% and 84%.

## 3. What the additions showed

Run on real returns on 2026-12-28, after commit `fb5b192` fixed the rules above.

- **Joint test.** Not rejected on either panel: p = 0.68 (primary) and p = 0.49 (secondary).
- **Pooled model.** The average sector is not distinguishable from XIC in any regime, on either panel.
- **1986 baseline.** 34 of 252 months changed regime. One of 28 conclusions changed: financials in
  Growth+/Inflation- on the secondary panel, the only regime result to exclude zero, no longer does.
  The joint tests are still not rejected (p = 0.49 and p = 0.48).

One implementation detail changed after the first real run, for speed: the detectable size of the
joint tests averages over 500 random patterns of effects instead of 2,000. Statistics, p-values and
conclusions are not affected.

## 4. Amendments of 2026-12-29

Decided by the project owner after the results in section 3 were known, and before any strategy was
tested.

- **Month clustering becomes primary in the pooled model.** Section 2b reported the wider of two
  intervals. That rule was not principled: it mixed a sound method with an unreliable one. With 251
  or 178 months, clustering by month is adequate. Three or four sectors are far below what
  cluster-robust inference requires. The interval clustered by month and sector stays beside it as a
  sensitivity, labelled unreliable. **This makes the reported intervals narrower, and it was done
  after seeing them. No conclusion changed:** the average sector is still not distinguishable from
  XIC in any regime on either panel.
- **Execution timing is explicit.** Trades wait for the next day's close, and that mode governs.
  Price signals may not use the signal day's own close. Results so far had assumed it.
  - *Effect:* 1 of 28 regime conclusions and 1 of 280 event conclusions changed. On the primary
    panel, materials in Growth-/Inflation+ now exclude zero (+2.49% a month, +0.10 to +5.17), and so
    do materials in the month after CPI crosses above 3% (-4.79%, -9.64 to -0.41). That is 1 of 12
    regime results and 1 of 93 event results, no more than luck would produce. The joint tests are
    still not rejected (p = 0.53 and p = 0.24).
- **Short-sale proceeds earn nothing by default.** They had earned the full risk-free rate. No
  portfolio has held a short, so no result changed.

## 5. The first strategy test, fixed before it was run

Written on 2026-12-29, before any strategy was run on real prices. The method had been tested only
on invented data. The settings are in `config/validation.yaml`, committed together with this entry.

**Purpose.** To exercise the four honest tests on something simple. The strategy is a well-known
rule, chosen because it is trivial, not because it is expected to work.

- **Rule.** Hold XIC when its total-return price is above its own moving average at the month-end
  close, otherwise hold cash at the Bank of Canada rate. Trade at the next day's close, with costs
  of 10 basis points.
- **Variants.** 30 lookbacks: 10 to 300 trading days, in steps of 10. The PBO paper asks for many
  more than 10 variants.
- **Trials.** 30 lookbacks on two panels in two execution modes make 120 registered trials.
  `same_close` is not achievable for this rule. It is run only to show the size of the bias, and
  those trials still count. All 120 count towards N, although closely related variants are not
  independent. That lowers the Deflated Sharpe Ratio, so it errs on the cautious side.
- **Walk-forward.** At least 60 full months of training, expanding by 12 months at a time. Each time,
  the lookback with the best net Sharpe ratio so far is held for the next 12 months. In-sample is the
  average training Sharpe of the chosen lookbacks. Out-of-sample is one joined portfolio.
- **PBO.** 16 blocks, over all days of the panel, on net returns above the risk-free rate.
- **Deflated Sharpe.** Applied to the lookback with the best net Sharpe over the whole panel. N is
  the registry's count for the family. The variance is taken across the trials on that panel.
- **Bootstrap.** 10,000 resamples, seed 42, out-of-sample days only, net, against XIC on the same
  days. The block length is the longest that the autocorrelation rule gives for the strategy, XIC,
  and the gap between them.
- **Pass marks**, applied to `next_close` on each panel separately. All three are needed:
  1. p-value below 0.05 that the Sharpe ratio is no better than XIC's.
  2. PBO below 0.05, the level the paper suggests. At 0.5 or more the verdict is "likely overfit".
  3. Deflated Sharpe above 0.95.
- **What the Deflated Sharpe cannot show.** It compares with zero, not with the market. A rule that
  mostly holds XIC can score well just because XIC rose. Only the first test asks whether it beats
  XIC.
- **What will be reported.** Every variant, on both panels, whatever the result.

### What it showed

Run once on 2026-12-29 with the settings above. Nothing was changed afterwards. **The strategy fails
two of the three tests on both panels, so it is not shown to work.**

- Primary: p = 0.14 (fails), PBO = 0.21 (fails), deflated Sharpe = 0.97 (passes).
- Secondary: p = 0.40 (fails), PBO = 0.25 (fails), deflated Sharpe = 0.99 (passes).
- Two of the 30 lookbacks, 260 and 270 days, gave identical signals. Both still count as trials.

## 6. Deflated Sharpe against the benchmark, added after seeing the results in section 5

Decided by the project owner on 2026-12-29, **after** the first strategy's results were known.
This entry was committed before the new figure was computed.

- **Reason.** The Deflated Sharpe in section 5 compares a strategy with zero, that is, with cash. For
  a rule that is either in XIC or in cash, that is close to uninformative: it passes whenever XIC
  rose enough. The question is whether the rule beats XIC.
- **What is added.** A second Deflated Sharpe on active returns: the strategy's daily net return
  minus XIC's on the same days. The formula is the same, and N is the same registry count.
- **Fixed here, because the request leaves it open.**
  - It is applied to the same lookback as the first version: the one with the best net Sharpe over
    the whole panel. It is not chosen again to suit the new measure.
  - The variance across trials is that of their active-return Sharpe ratios on that panel, so it
    describes the figure being deflated. Each trial's value is added to `data/trials.parquet` as a
    new column. No row is added or removed, and no existing value changes.
- **What counts.** "DSR vs benchmark" replaces "DSR vs cash" in the verdict, with the same pass mark
  of 0.95. "DSR vs cash" stays visible, with a note on why it can pass while the strategy fails.
- **Limit.** Active returns are not adjusted for risk. A rule that spends time in cash gives up part
  of XIC's average return in exchange for less risk, and this measure counts only what it gives up.
  The bootstrap test compares Sharpe ratios, so it does credit lower risk. The two are read together.
- **Direction.** This can only make the verdict stricter or leave it as it is, because the strategy
  already passes "DSR vs cash" on both panels.

### What it showed

- **DSR vs benchmark is 0.12 on the primary panel and 0.07 on the secondary.** It fails on both, so the
  strategy now fails three of three tests. DSR vs cash is unchanged at 0.97 and 0.99.
- The 80-day lookback also has the best active-return Sharpe on both panels (+0.02 and -0.08), so
  keeping the same lookback made no difference.
- The registry still has 120 rows. The new column was added after checking that every earlier value
  was identical.

## 7. What choosing the lookback was worth, stated after seeing the results

Logged on 2026-12-29. This is a description of the strategy in section 5, not a preregistered test.

- **The finding.** In the training years, the lookback chosen each year led the average fixed
  lookback by 0.28 in Sharpe ratio on the primary panel and 0.35 on the secondary. In the testing
  years that followed, the lead was 0.17 and 0.08. So 0.11 and 0.27 of it disappeared.
- **What it does not say.** The yearly choice did not do worse than a fixed lookback. An earlier
  summary in this project used the shrinkage of 0.11 and 0.27 as if it were a shortfall, which was
  wrong. In testing it still beat the average of the 30 fixed lookbacks.
- **How sure that remaining lead is.** The 95% bootstrap interval is -0.03 to +0.36 on the primary
  panel and -0.17 to +0.33 on the secondary. Neither is distinguishable from zero.
- **What to expect.** Part of the training lead is automatic, because the best of 30 always looks
  better than the average of 30. Shrinkage is therefore the normal result, not a surprise.

## 8. Strategies built in the app

Written on 2026-12-29, before any such strategy was run on real prices.

- **What a visitor sets.** A trigger, the response of each sector while it is on (long, short, cash or
  a weight), what to hold while it is off, a holding period, and a transaction cost.
- **Timing.** Signals are read at the last close of each month and traded at the next day's close.
  `same_close` is run too and shown only as a comparison.
- **What is counted.** Every strategy is run with five holding periods: 1, 2, 3, 6 and 12 months. PBO
  needs that set, because it asks how well the best past setting does afterwards. All five are trials,
  on each panel and in each execution mode. Changing the cost makes a new configuration.
- **In-sample and out-of-sample.** The first 60 months, and everything after. Nothing is chosen again
  over time, so there is one split. The later months are not truly unseen: a visitor can look at
  the whole history and try again.
- **N.** All registered trials, whatever their family, plus the trials of the session. The two are
  shown apart. The spread across trials is that of the same pool on the same panel. It is never
  allowed to fall during a session, nor below that of the registered trials, so trying more can only
  raise the bar.
- **Verdict.** Only "fails" or "not validated", never "passes". It fails if the bootstrap p-value or PBO
  misses its mark. The Deflated Sharpe is shown as a diagnostic and does not decide, because its
  trial count is borrowed from another strategy family.
- **Validation.** `scripts/register_strategies.py` reads a file downloaded from the app. It holds every
  strategy tried in that session, not only the best one. The script registers all of them in the
  family `strategy_lab` before judging any, uses 10,000 resamples, and applies the three pass marks
  of sections 5 and 6 with N read from that family. Only its result counts.
- **A gap that cannot be closed.** Trials from other sessions, or from before a page reload, are not in
  the file. N can be understated there, and nothing in the app can detect it.

### Changes after this section was written

- **2026-12-29, bootstrap.** A resample in which the strategy holds no invested day now has a Sharpe
  ratio of zero, as in the PBO test. Before, it was undefined and dropped out, which could make the
  p-value too low. Found while running the app on a strategy with a published answer. Rerunning the
  strategy of section 5 gave identical results, because it never has such a resample.
- **2026-12-29, verdict scope restated, not changed.** For a strategy registered by the script, the
  Deflated Sharpe against the benchmark is one of the three tests that decide. Only for a strategy
  built in a session is it a diagnostic.

## 9. The monthly version of the strategy builder

Written on 2026-12-29, before any monthly figure was computed.

- **Why.** Building a strategy needs each ETF's returns, and the app may only read committed files.
  Daily returns rebuild Yahoo's adjusted price history, so they will not be published. The project
  owner decided to publish monthly returns instead. [DATA_TERMS.md](DATA_TERMS.md) gives the reasoning.
- **Where it applies.** Only where the daily file is missing, as in the public app. A copy with the daily
  file keeps the method of section 8. The page says which one is in use. Results differ between them.
- **Returns.** One figure per fund per month, from the close on one trade day to the close on the next.
  Trade days are the first trading day of each month, the day after the signal. Returns between
  calendar month-ends would assume trading at the close that produced the signal, which
  section 8 rules out. The month in progress is left out.
- **Price signals.** They need month-end closes, so they are worked out by the script and stored as
  answers, not prices: whether each fund closed above its average, and each sector's momentum rank.
  - *10-month moving average*, in place of 200 days: the average of the last ten month-end
    closes, this month's included. It is the usual monthly form of the 200-day rule (Faber, 2007). The
    two are close but not identical.
  - *12-1 month momentum*: unchanged, because it already used month-end closes.
  - *50-day average and RSI(14)*: dropped. Both need daily prices.
- **Regime and event triggers.** Unchanged.
- **Holding periods, samples, pass marks and verdicts.** As in section 8, including the first 60
  months as in-sample and "fails" or "not validated" as the only answers.
- **Execution.** Only `next_close`. The `same_close` comparison needs a second set of returns, so it
  is not run. Each strategy is therefore five trials on each panel instead of ten.
- **Figures.** Sharpe, Sortino and volatility use monthly returns and the square root of 12. The
  bootstrap and PBO resample months. The worst fall is measured between trade days, so it misses
  falls inside a month and looks smaller than the daily figure.
- **Costs.** Charged at each trade, as before. The borrowing cost of a short is one twelfth of the annual
  rate a month, on its value at the start of the month.
- **Registering.** A strategy carries its version, monthly or daily, and the script judges it on
  that version. Both kinds count towards the same N.
- **Check to be reported.** A portfolio without shorts must grow by the same amount in both versions
  between the same trade days, because only the sampling differs. Any gap beyond rounding is an error.

### What the check showed

- Run on portfolios whose results were already published: XIC, and all of a panel's sectors held
  equally. On every trade day the two versions agree to within 0.0005%, on both panels.
- The worst fall differs a lot, as expected: -29% monthly against -43% daily for the four sectors since 2012.
- A related fault was found on invented data and fixed. Rounding noise in a portfolio holding only cash could be
  read as a Sharpe ratio. Returns that vary by less than one part in a trillion now have none. The
  registered results were rerun and are identical.

## 10. The live rule and its prediction

Fixed on 2026-12-29, before the rule was run on any real return.

- **The rule.** While the regime is Growth+ / Inflation+, hold energy (XEG) and materials (XMA) in equal
  parts. Otherwise hold XIC. The regime is read at each month's last close and traded at the next day's
  close. The holding period is one month and trading costs 10 basis points.
- **Why this rule.** The live record exists to test this project's own question outside the sample. The
  reasons come from the mechanisms in `config/sectors.yaml`, which were written first: growth raises demand
  for commodities, and both sectors sell them. It was not chosen on backtested performance. Its backtest
  had not been run when it was chosen. The regime results of the whole study had been seen, though, and
  they include both sectors in this regime, so the choice is not blind.
- **The rule cannot change once the record begins.** If it is ever changed, that is a new record with a new
  start date, never a revision of this one.
- **What is published before the first signal.** The full test suite on both panels, with the verdict,
  whatever it is, in a commit of its own.

### How the backtest becomes a prediction

Fixed here, so that the wording cannot be fitted to the result.

- **An edge is predicted** only if the rule passes all three tests on both panels.
- **A shortfall is predicted** only if, on both panels, the 95% interval for its Sharpe ratio minus XIC's in
  the later months lies wholly below zero.
- **In every other case the prediction is: the live record will track XIC within noise.**

### What "within noise" means

- **Measure.** The value of the live portfolio divided by the value of XIC, both after costs.
- **Range.** 95% of resampled histories of that ratio, from the primary panel's whole backtest at the next
  day's close: 10,000 resamples, seed 42. Blocks of days are drawn, with the longest expected length that the
  usual rule asks for among the daily gaps and their squares, because the gaps come in clusters.
- **Centre.** When the prediction is "within noise", the average daily gap is removed first, so the range is what
  chance alone would give. Otherwise it is kept.
- **When it is judged.** After 252, 504 and 756 trading days, and the last of these decides. The range holds for one
  chosen day, so a line watched every day will leave it sometimes by chance.
- **When it is not a test.** Outside its regime the rule holds XIC and cannot differ from it. If it has held
  energy and materials on fewer than 63 trading days by a checkpoint, the answer is "not tested",
  not "held up".
- **What the answer can show.** Staying inside the range means that the prediction held up. It does not prove
  that the rule has no edge, because a small one would also stay inside. The expected time needed to
  detect an edge as large as the backtest's is published beside it.

### What the backtest showed

Added on 2026-12-29, after the run and before any live signal. `data/live_backtest.md` has every figure.

- **Verdict: the rule fails all three tests on both panels.** Its Sharpe ratio minus XIC's in the later months
  is -0.11 (-0.37 to +0.14) on the primary panel and +0.03 (-0.33 to +0.37) on the secondary. Neither
  is distinguishable from zero in this sample. Over the whole primary panel it earned 0.6% a year less than
  XIC after costs.
- **Prediction, by the rules above: the live record will track XIC within noise.** After 756 trading days the
  live portfolio should be worth between 0.76 and 1.46 times as much as XIC.
- **There is no time to detect.** The backtest has no positive edge to look for.
- **Added after seeing the result: how weak the test is.** That range is wide. Over three years, only a true lead
  or shortfall of about 17% a year would break it 80% of the time. So a prediction that holds up is
  weak evidence, and the page says so. This changes neither the prediction nor the range.

## 11. Two sharper predictions

Method fixed on 2026-12-29, before either was computed and before any live signal. The prediction in section 10
stays exactly as published. Its range is so wide that it can hardly fail, so two are added that can.

**Already known when this was written.** The backtest held energy and materials on 31% of days, and the study's
regime counts and run lengths were published. The backtest's tracking error had not been computed.

### Prediction 2: the signal path

- **Measure.** The share of days in the live ledger on which the rule holds energy and materials instead of XIC.
  It uses no returns.
- **Method.** The primary panel's monthly regimes are resampled with the stationary bootstrap: 10,000 paths,
  seed 42, with the block length that the usual rule gives for the on/off series. Every path starts from a past
  month with the same regime as the latest reading, because the live record starts from a known regime. Each
  month brings its own number of trading days. The interval holds 95% of paths.
- **When it is judged.** Once, at the first of 126, 252, 504 or 756 trading days where the interval is no wider
  than 50 points, so that it rules out at least half of what could happen. If none is that narrow, it is judged at
  756 days and the page says that it can hardly fail.
- **When it is not a test.** If more than 10% of the ledger's days have no signal file, the answer is "not
  tested", because the daily job would then be what is measured.

### Prediction 3: tracking error against XIC

- **Measure.** The square root of the mean squared daily gap in return between the live portfolio and XIC, times
  the square root of 252.
- **Method.** The gap is zero on days when the rule holds XIC, so an interval over all days would mostly repeat
  prediction 2. The interval is therefore made for the days away from XIC, and multiplied by the square root of the
  live share of such days. It comes from the backtest's own days away from XIC on the primary panel, by the
  stationary bootstrap: 10,000 resamples, seed 42, with the longer of the block lengths for the gaps and
  their squares. It is made for 63, 126 and 252 days away, and the largest of these that the record has reached
  is used.
- **When it is judged.** Once, at the first of 252, 504 or 756 trading days by which the rule has been away from
  XIC on at least 63 days. If that never happens, the answer is "not tested".

### Rules for both

- **Check on the past.** The published interval is compared with every past stretch of the same length. If fewer
  than 90% fall inside, it is widened equally at both ends, in points for the share and in ratio for the tracking
  error, until 95% do. The share found before widening is published. This check uses the same data as the
  interval, so it can reveal a poor method but cannot prove a good one.
- **Start date.** The first interval depends on the latest regime reading. If the first signal is not made by
  2027-01-29, the record may not start until these predictions have been computed and published again.
- **Three predictions, more chances to fail.** Each is judged on its own at 95%. If all three methods are right and
  independent, there is still about a 14% chance that at least one fails.
- **Frozen together.** The first signal fixes all three. A test compares them with that commit.

### What the two came out as

Added on 2026-12-29, after the run and before any live signal.

- **Signal path: 3% to 56% of the first 756 trading days, and it can hardly fail.** It was meant to resolve within
  months, and it does not. Regimes last so long that after 126 days anything from 0% to 100% is ordinary. No
  interval reaches the 50 points asked for: the one at 756 days is 53 points wide. It would catch a regime
  that is stuck on or off, and little else.
- **Tracking error: 10% to 21% a year on days away from XIC,** once there are 252 such days. This one can fail.
  The intervals for all three lengths missed more than 10% of past stretches and were widened by the rule above.
- **Added after seeing the result: the chance of 63 days away from XIC.** From the same resampled paths, it is 25%
  by day 252, 65% by day 504 and 88% by day 756. So the tracking error is more likely to be judged
  after two years than after one. This changes no interval and no date.
