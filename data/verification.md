# Series verification

The sections between `generated` markers are written by `scripts/verify_series.py` and
`scripts/validate_equity_series.py`. Phase 2 passes only when neither reports a failure.

## Amended anchors

- **Unemployment** peaks at 14.2% in May 2020, confirmed by the project owner against the live
  endpoint. Statistics Canada first published 13.7%
  ([2020-06-05](https://www150.statcan.gc.ca/n1/daily-quotidien/200605/dq200605a-eng.htm)).
- **GZ spread and EBP** replace the US high-yield spread. They use shape anchors, because exact
  values on a series that restates its history would fail on their own.
- **Policy rate, number of changes.** "At most 8 changes a year" was wrong, because the Bank also
  moves between scheduled meetings: 2001 had nine changes. The anchor now requires every change
  to fall on an announcement date or the next business day. From 2022 the data shows each
  change one business day after its announcement.
- **Policy rate, peak.** The anchor "peaks at 5.00% in July 2023" was written for data that began
  in 2009. The rate was 5.75% in 2000, so on the longer history the unrestricted claim is false.
  The anchor now covers April 2009 onward. Approved by the project owner on 2026-12-28.
- **Price returns.** The 0.3-point limit against NAV returns compared two different quantities.
  It is replaced by a corporate-action gate, and by a return comparison in which every gap must
  be explained.

## Recorded observations

Not pass/fail conditions. Values in the 2026-12-28 vintage:

| Series | Month | Value |
|---|---|---|
| GZ spread, all-time maximum | 2008-11 | 7.844395345971491 |
| GZ spread, 2020 maximum | 2020-03 | 3.821601559476067 |
| EBP, all-time maximum | 2008-10 | 3.41943442056339 |
| EBP, 2020 maximum | 2020-03 | 1.1899173047733145 |

<!-- generated:anchors -->
## Anchors

Run on 2026-12-28: 19 anchors checked, 1 failed.
- Not retrieved: wti: EIA_API_KEY is not set. Locally, copy .env.example to .env and fill it in. On GitHub Actions, add it as a repository secret. On Streamlit Community Cloud, add it under the app's Secrets settings.

| Series | Required anchor | Observed | Result |
| --- | --- | --- | --- |
| boc_policy_rate | Changes only on announcement dates or the next business day, never daily | 80 changes since 1999-03, elsewhere: none | pass |
| boc_policy_rate | 0.25% on every day from 2020-03-27 through 2022-03-01 | 0.25 to 0.25 | pass |
| boc_policy_rate | Highest since April 2009 is 5.00%, first reached in July 2023 | 5 first on 2023-07-13 | pass |
| usdcad | Every observation in the last 10 years is above 1.0 | minimum 1.204 since 2016-12-28 | pass |
| goc_2y vs goc_10y | 2-year above 10-year on most days of 2023 | 100% of days | pass |
| goc_2y vs goc_10y | 2-year above 10-year on most days of 2024 | 73% of days | pass |
| cpi | Index values since 2003 lie between 100 and 180 | 102 to 170.4 | pass |
| cpi (year over year, since 1992) | All-time maximum falls in 2022-06, between 8 and 8.2 | 8.13 in 2022-06 | pass |
| unemployment_rate | All-time maximum falls in 2020-05, between 14.1 and 14.3 | 14.20 in 2020-05 | pass |
| wti | All | not retrieved: ['wti'] | **FAIL** |
| gz_spread | All-time maximum falls in 2008-11, between 7 and 8.5 | 7.84 in 2008-11 | pass |
| gz_spread | 2020 maximum falls in 2020-03, between 3.3 and 4.3 | 3.82 in 2020-03 | pass |
| gz_spread | Monthly from 1973-01, no missing months | 647 months, 1973-01 to 2026-11 | pass |
| ebp | All-time maximum falls in 2008-10, between 3 and 3.9 | 3.42 in 2008-10 | pass |
| ebp | 2020 maximum falls in 2020-03, between 0.8 and 1.6 | 1.19 in 2020-03 | pass |
| ebp | Monthly from 1973-01, no missing months | 647 months, 1973-01 to 2026-11 | pass |
| boc_policy_rate (seam 2009-04-21) | Both sources agree on every shared day | 0 of 4597 shared days differ | pass |
| usdcad (seam 2017-01-03) | Average gap over the shared days is under 0.1% | -0.010% over 82 days (standard deviation 0.12%) | pass |
| usdcad (seam 2017-01-03) | Move across the join is within 3 standard deviations of a normal day | +0.06% (normal daily deviation 0.65%) | pass |
<!-- /generated:anchors -->

<!-- generated:series -->
## Resolved series

"none" means the provider has no observation for that date. "withheld" marks values whose terms do not allow republication; the script prints them to the console.

| Series | Provider's label | Unit | Frequency | First | Last | Min | Max | Mean | Latest | 2008-10-15 | 2020-03-20 | 2020-04-20 | 2020-05-31 | 2022-06-30 | 2023-07-31 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| boc_policy_rate | Target for the overnight rate (business daily): Also called the policy interest rate, the average rate that the Bank of Canada wants to see in the market for overnight money market financing. (V39079) | Percent | Business daily | 1999-03-01 | 2026-12-23 | 0.25 | 5.75 | 2.24 | 2.75 | 2.50 | 0.75 | 0.25 | none | 1.50 | 5.00 |
| usdcad | USD/CAD: Daily average exchange rate of the US dollar in Canadian dollars. | Canadian dollars per US dollar | Business daily | 1950-10-02 | 2026-12-24 | 0.92 | 1.61 | 1.18 | 1.43 | 1.18 | 1.43 | 1.41 | none | 1.29 | 1.32 |
| goc_2y | Benchmark bond yield, 2-year: The yield on the Government of Canada 2-year benchmark bond. This series reflects the prevailing interest rate for the 2-year term and is used to monitor short-term government borrowing costs. | Percent | Business daily | 2001-01-02 | 2026-12-24 | withheld | withheld | withheld | withheld | withheld | withheld | withheld | withheld | withheld | withheld |
| goc_10y | Benchmark bond yield, 10-year: The yield on the Government of Canada 10-year benchmark bond. This series represents the prevailing market interest rate for the 10-year Government of Canada bond and is used as a reference for financial market analysis and reporting. | Percent | Business daily | 2001-01-02 | 2026-12-24 | withheld | withheld | withheld | withheld | withheld | withheld | withheld | withheld | withheld | withheld |
| cpi | Canada;All-items (table 18100004) | 2002=100 | Monthly | 1914-01-01 | 2026-11-01 | 5.90 | 170.40 | 51.10 | 169.30 | 114.50 | 136.60 | 135.70 | 136.10 | 152.90 | 158.10 |
| unemployment_rate | Canada;Unemployment rate;Total - Gender;15 years and over;Estimate;Seasonally adjusted (table 14100287) | Percent | Monthly | 1976-01-01 | 2026-11-01 | 4.80 | 14.20 | 8.00 | 6.40 | 6.40 | 8.50 | 13.70 | 14.20 | 4.90 | 5.40 |
| gz_spread | Gilchrist-Zakrajsek corporate credit spread (column gz_spread) | Percentage points | Monthly | 1973-01-01 | 2026-11-01 | 0.56 | 7.84 | 1.73 | 1.08 | 7.14 | 3.82 | 2.89 | 2.52 | 1.94 | 1.31 |
| ebp | Excess bond premium (column ebp) | Percentage points | Monthly | 1973-01-01 | 2026-11-01 | -1.07 | 3.42 | 0.07 | -0.07 | 3.42 | 1.19 | 0.66 | 0.41 | 0.08 | 0.05 |
| us_term_spread | Daily Treasury par yield curve, 10 Yr - 2 Yr | Percent | Business daily | 1990-01-02 | 2026-12-28 | -1.08 | 2.91 | 0.99 | 0.19 | 2.40 | 0.55 | 0.43 | none | 0.06 | -0.91 |
<!-- /generated:series -->

<!-- generated:price-gate -->
## Price provider: yahoo

### Hard gate: corporate actions

**Passed:** 26 of 26 checks pass.

Every split the provider reports is compared with the issuer's published record. "Unlisted"
looks for adjustments the provider made without reporting them. Cash distributions are checked
for one year only, so older ones are covered by the return comparison below and not one by one.

| Ticker | Date | Check | Finding | Result |
| --- | --- | --- | --- | --- |
| XEG.TO | 2008-08-06 | 4 split | issuer split 4 for 1, applied | pass |
| XFN.TO | 2008-08-06 | 2 split | issuer split 2 for 1, applied | pass |
| XIC.TO | 2008-08-06 | 4 split | issuer split 4 for 1, applied | pass |
| XIC.TO | 2021-12-30 | 0.987 split | false: $0.37717 reinvested distribution, unit count unchanged, corrected | pass |
| XIT.TO | 2020-12-30 | 0.947 split | false: $2.55091 reinvested distribution, unit count unchanged, corrected | pass |
| XIT.TO | 2021-12-30 | 0.942 split | false: $3.23066 reinvested distribution, unit count unchanged, corrected | pass |
| XIT.TO | 2024-12-30 | 0.984 split | false: $1.08206 reinvested distribution, unit count unchanged, corrected | pass |
| XMA.TO | 2008-08-06 | 2 split | issuer split 2 for 1, applied | pass |
| XRE.TO | 2021-12-30 | 0.988 split | false: $0.24546 reinvested distribution, unit count unchanged, corrected | pass |
| XST.TO | 2021-12-30 | 0.988 split | $0.90753 reinvested distribution, listed but not applied to prices | pass |
| XST.TO | 2024-08-09 | 2 split | issuer split 2 for 1, applied | pass |
| XST.TO | 2024-12-30 | 0.967 split | $1.86192 reinvested distribution, listed but not applied to prices | pass |
| XUT.TO | 2021-12-30 | 0.983 split | $0.55481 reinvested distribution, listed but not applied to prices | pass |
| XIC.TO | all days | unlisted | 0 of 6490 closes off the cent grid | pass |
| XFN.TO | all days | unlisted | 0 of 6465 closes off the cent grid | pass |
| XEG.TO | all days | unlisted | 0 of 6469 closes off the cent grid | pass |
| XMA.TO | all days | unlisted | 0 of 5271 closes off the cent grid | pass |
| XUT.TO | all days | unlisted | 0 of 3746 closes off the cent grid | pass |
| XST.TO | all days | unlisted | 0 of 3746 closes off the cent grid | pass |
| XIT.TO | all days | unlisted | 0 of 6469 closes off the cent grid | pass |
| XRE.TO | all days | unlisted | 0 of 6073 closes off the cent grid | pass |
| XEG.TO | 2025-12 to 2026-11 | cash distributions | all 4 match the issuer's releases | pass |
| XFN.TO | 2025-12 to 2026-11 | cash distributions | all 12 match the issuer's releases | pass |
| XIC.TO | 2025-12 to 2026-11 | cash distributions | all 4 match the issuer's releases | pass |
| XMA.TO | 2025-12 to 2026-11 | cash distributions | all 4 match the issuer's releases | pass |
| XUT.TO | 2025-12 to 2026-11 | cash distributions | all 12 match the issuer's releases | pass |

### Corrections applied

| Ticker | Date | Wrong factor | Issuer evidence | Fix |
| --- | --- | --- | --- | --- |
| XIC.TO | 2021-12-30 | 0.987 | BlackRock Canada reported a $0.37717 reinvested capital gains distribution per unit for 2021, with the new units consolidated at once so that the unit count did not change. [Source](https://www.globenewswire.com/news-release/2021/12/30/2359434/0/en/BlackRock-Canada-Announces-Final-Annual-Reinvested-Capital-Gains-Distributions-for-the-iShares-ETFs.html) | Multiply all prices before 2021-12-30 by 0.987, which removes the false adjustment. |
| XRE.TO | 2021-12-30 | 0.988 | BlackRock Canada reported a $0.24546 reinvested capital gains distribution per unit for 2021, with the new units consolidated at once so that the unit count did not change. [Source](https://www.globenewswire.com/news-release/2021/12/30/2359434/0/en/BlackRock-Canada-Announces-Final-Annual-Reinvested-Capital-Gains-Distributions-for-the-iShares-ETFs.html) | Multiply all prices before 2021-12-30 by 0.988, which removes the false adjustment. |
| XIT.TO | 2020-12-30 | 0.947 | BlackRock Canada reported a $2.55091 reinvested capital gains distribution per unit for 2020, with the new units consolidated at once so that the unit count did not change. [Source](https://www.globenewswire.com/news-release/2020/12/31/2151924/0/en/BlackRock-Canada-Announces-Final-Annual-Reinvested-Capital-Gains-Distributions-for-the-iShares-ETFs.html) | Multiply all prices before 2020-12-30 by 0.947, which removes the false adjustment. |
| XIT.TO | 2021-12-30 | 0.942 | BlackRock Canada reported a $3.23066 reinvested capital gains distribution per unit for 2021, with the new units consolidated at once so that the unit count did not change. [Source](https://www.globenewswire.com/news-release/2021/12/30/2359434/0/en/BlackRock-Canada-Announces-Final-Annual-Reinvested-Capital-Gains-Distributions-for-the-iShares-ETFs.html) | Multiply all prices before 2021-12-30 by 0.942, which removes the false adjustment. |
| XIT.TO | 2024-12-30 | 0.984 | BlackRock Canada reported a $1.08206 reinvested capital gains distribution per unit for 2024, with the new units consolidated at once so that the unit count did not change. [Source](https://www.globenewswire.com/news-release/2024/12/28/3002377/0/en/BlackRock-Canada-Announces-Final-Annual-Reinvested-Capital-Gains-Distributions-for-the-iShares-ETFs.html) | Multiply all prices before 2024-12-30 by 0.984, which removes the false adjustment. |

### Soft check: returns against the issuer's NAV

**Passed:** 20 of 20 gaps are
explained, and each must be under 0.5 points a year.

The series were validated against the issuer's published NAV total returns to 2026-11-30,
after corrections. The figures were read on 2026-12-28 from the product pages linked
below. Their terms bar republication, so neither the figures nor the size of any gap appears
here. Attribution is by elimination, not by measuring the premium or discount. The optional
funds have no issuer figures on record, so only the hard gate covers them.

| Ticker | Window | Attribution | Result |
| --- | --- | --- | --- |
| XIC.TO | 1y | premium/discount: every distribution in the window is verified | pass |
| XIC.TO | 3y | end-date premium/discount: same total gap as the 1-year window | pass |
| XIC.TO | 5y | within the issuer's rounding | pass |
| XIC.TO | 10y | end-date premium/discount: same total gap as the 1-year window | pass |
| XFN.TO | 1y | premium/discount: every distribution in the window is verified | pass |
| XFN.TO | 3y | within the issuer's rounding | pass |
| XFN.TO | 5y | start-date premium/discount: absent from the 10-year window | pass |
| XFN.TO | 10y | within the issuer's rounding | pass |
| XEG.TO | 1y | premium/discount: every distribution in the window is verified | pass |
| XEG.TO | 3y | end-date premium/discount: same total gap as the 1-year window | pass |
| XEG.TO | 5y | end-date premium/discount: same total gap as the 1-year window | pass |
| XEG.TO | 10y | within the issuer's rounding | pass |
| XMA.TO | 1y | premium/discount: every distribution in the window is verified | pass |
| XMA.TO | 3y | end-date premium/discount: same total gap as the 1-year window | pass |
| XMA.TO | 5y | within the issuer's rounding | pass |
| XMA.TO | 10y | within the issuer's rounding | pass |
| XUT.TO | 1y | premium/discount: every distribution in the window is verified | pass |
| XUT.TO | 3y | end-date premium/discount: same total gap as the 1-year window | pass |
| XUT.TO | 5y | within the issuer's rounding | pass |
| XUT.TO | 10y | within the issuer's rounding | pass |

Product pages: [XIC.TO](https://www.rbcgam.com/en/ca/products/etfs/XIC/detail), [XFN.TO](https://www.rbcgam.com/en/ca/products/etfs/XFN/detail), [XEG.TO](https://www.rbcgam.com/en/ca/products/etfs/XEG/detail), [XMA.TO](https://www.rbcgam.com/en/ca/products/etfs/XMA/detail), [XUT.TO](https://www.rbcgam.com/en/ca/products/etfs/XUT/detail)
<!-- /generated:price-gate -->

<!-- generated:window -->
## Study panels

Every headline result is reported on both. A panel's window is the time covered by all of its funds and every macro series. A full cycle runs from one peak to the next, or one trough to the next. Recession dates: [C.D. Howe Institute Business Cycle Council](https://cdhowe.org/council/business-cycle-council/). In June 2026 the Council declined to call a recession for late 2025 and early 2026.

| Panel | Funds | Start | End | Years | Limited by | Recessions | Full cycles |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Primary | XIC, XFN, XEG, XMA | 2005-12-28 | 2026-12-23 | 21.0 | XMA.TO | 2 | 1 |
| Secondary | XIC, XFN, XEG, XMA, XUT | 2012-01-24 | 2026-12-23 | 14.9 | XUT.TO | 1 | 0 |

Not included, because it was not retrieved: wti: EIA_API_KEY is not set. Locally, copy .env.example to .env and fill it in. On GitHub Actions, add it as a repository secret. On Streamlit Community Cloud, add it under the app's Secrets settings.
<!-- /generated:window -->

<!-- generated:policy-rate -->
## Policy rate changes between scheduled meetings

| Announced | First day in the data | Change | Note |
| --- | --- | --- | --- |
| 2001-09-17 | 2001-09-17 | -0.50 | After the September 11 attacks. |
| 2008-10-08 | 2008-10-08 | -0.50 | Coordinated cut with other central banks. |
| 2020-03-13 | 2020-03-16 | -0.50 | COVID-19. In the data from Monday 2020-03-16. |
| 2020-03-27 | 2020-03-27 | -0.50 | COVID-19. |

The busiest year was 2001, with 9 changes.
<!-- /generated:policy-rate -->
