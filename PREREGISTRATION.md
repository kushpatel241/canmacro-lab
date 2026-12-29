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
