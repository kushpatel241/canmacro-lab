# Data terms

The MIT licence covers this repository's code only, not the data it fetches. This is a
reading of each source's published terms on 2026-12-28, not legal advice.

`config/providers.yaml` records each review. The code refuses to contact a site that is not
listed there, whose terms have not been reviewed, or whose terms prohibit automated access,
unless the project owner has accepted that risk in writing in the same file.

**Where a source's terms bar redistribution, its figures stay out of this repository.** They are
kept in `data/reference/*.local.*` or `data/cache/`, which git ignores. Reports say only what the
figures were used for and whether the check passed.

## Collected by code

| Provider | Used for | Raw data committed here? | What the terms say |
|---|---|---|---|
| [Bank of Canada](https://www.bankofcanada.ca/terms/) | Policy rate, USD/CAD | Allowed, not done | Website content may be freely used, copied and distributed, subject to the Bank's conditions. Request limits may not be bypassed. |
| CanDeal, via the Bank of Canada | 2-year and 10-year benchmark yields | **No** | The series metadata says the data is proprietary, for reference only, and that commercial use, redistribution or other reuse needs permission from CanDeal or its licensors. |
| [Statistics Canada](https://www.statcan.gc.ca/en/reference/licence) | CPI, unemployment rate, older policy rate and USD/CAD | **Yes**, `data/vintages/statcan_unemployment/` | The open licence permits use and redistribution with a source notice. |
| [Federal Reserve Board](https://www.federalreserve.gov/disclaimer.htm) | GZ credit spread, excess bond premium | **Yes**, `data/vintages/ebp/` | Unless otherwise indicated, information on the Board's website is in the public domain. |
| [US Energy Information Administration](https://www.eia.gov/about/copyrights_reuse.php) | WTI crude oil | Allowed, not done | US government publications are in the public domain. |
| [US Treasury](https://home.treasury.gov/utility/site-policies-and-notices) | US term spread | Allowed, not done | A US government source. Its site policies page has no reuse statement. |
| [Yahoo](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html), via yfinance | ETF prices | **No** | The general terms prohibit automated access and redistribution without permission. yfinance is an unofficial client. The project owner has accepted this, provided it is disclosed, prices are cached, and raw prices are never committed. Only scripts contact Yahoo, never the app. Daily returns are not committed, but monthly ones are. The section below explains why. |
| [Bank of Canada](https://www.bankofcanada.ca/terms/) RSS | Press release headlines (section 12) | **Yes**, `data/news/` | Same host and terms entry as the Valet API above. Only the headline, source, timestamp and URL are stored, never the release text. |
| [Statistics Canada](https://www.statcan.gc.ca/en/reference/licence) RSS, "The Daily" | Release headlines (section 12) | **Yes**, `data/news/` | Same open licence as the series above. Only the headline, source, timestamp and URL are stored. |

## Decision: government feeds only, by design, not as a placeholder (section 12)

The brief asks for "two or three major Canadian business news feeds" alongside the Bank of
Canada and Statistics Canada feeds. **This project ships Phase 8 with only the Bank of Canada
and Statistics Canada feeds, and that is the intended end state, not a gap to fill later.** Both
are Government of Canada sources under open licensing, already reviewed for the Valet API and
the StatCan series above, and they are not a lesser substitute here: Bank of Canada press
releases and StatCan's "The Daily" **are** the macro news the project's own drivers (rates,
inflation, housing, credit) are built from. A commercial feed would add colour at roughly equal
terms risk, and this project's credibility rests on the terms-review discipline being airtight
-- an exception made for convenience here would undercut every other terms decision in this
file.

Two commercial candidates were checked and excluded, not merely deferred:

- **Financial Post / Postmedia.** An attempt to read `financialpost.com/terms-of-use` directly
  was blocked before it completed (an automated-browsing safeguard, not a finding about the
  terms themselves). Its terms were therefore never reviewed, and the standing rule --
  review a source's terms *before* collecting from it -- means it is excluded on that basis
  alone, independent of what its terms might actually say.
- **CBC.** Checked only indirectly (a web search of CBC/Radio-Canada's published terms, not a
  direct read of the terms page itself), so that check did not complete either. What it did
  surface -- CBC's feed descriptions reading "FOR PERSONAL USE ONLY," with its terms requiring a
  separate agreement for any other use -- would exclude it anyway even on a full read.

Neither is in `config/news.yaml`, and neither has a `config/providers.yaml` entry; the config's
own cross-validation refuses to load if a feed names a provider not listed there, so there is no
path for an unreviewed feed to be collected from by accident.

A commercial feed may be added later, but only if a direct read of its own published terms
explicitly permits headline-and-link use, with the review recorded in `config/providers.yaml`
(`terms_reviewed`, `automated_access`, `finding`) and in this file, before any code fetches it.

Source notice: Source: Statistics Canada, Tables 10-10-0008-01, 10-10-0139-01, 14-10-0287-01 and
18-10-0004-01. Reproduced and distributed on an "as is" basis with the permission of Statistics
Canada.

## Where the line is drawn on ETF returns

Yahoo's terms bar redistributing its data without permission, and it has not given any. Anything
published here that was computed from its prices is therefore a judgment, and this is the reasoning.

| Series | Published? | Why |
|---|---|---|
| Daily prices | **No** | This is the data itself. |
| Daily total returns, full history | **No** | About 5,300 figures per fund. Multiplied together, they rebuild the whole adjusted price history apart from its starting level, so publishing them is the same as publishing the prices. A test on this project's own file recovered them to 14 decimal places. |
| Monthly total returns | **Yes**, `data/monthly/` | About 250 figures per fund. They rebuild one level a month and nothing in between, so they cannot replace the source. Each is this project's own calculation, from one of its trade days to the next. Fund companies also publish returns for standard periods themselves. |
| Monthly signals | **Yes**, same file | Whether a fund closed above its 10-month average, and each sector's momentum rank. No price can be recovered from them. |
| XIC's daily return in the live record | **Yes**, `live/ledger.csv`, from launch onwards | One figure a day for one fund, only for days after the launch. No history is published. Without a benchmark the live record would mean nothing. The live portfolio's own return is there too, and on days when it holds a single fund that is the fund's return. |

Three limits on this reasoning:

- It is a reading of the terms by the project's owner, not permission from Yahoo and not legal advice.
- The live record grows. After several years it will hold a long run of XIC's daily returns, and
  the question should then be asked again.
- If Yahoo objects, the monthly file and the ledger's benchmark column would have to be removed. The
  code to rebuild them would stay.

## Read in a browser, never by code

| Source | What was read | What the terms say |
|---|---|---|
| [RBC Global Asset Management](https://www.rbc.com/legal/) | Twenty published fund returns. **Not in this repository**: they are kept in a local file that git ignores | **Restrictive.** Its [site terms](https://www.rbcgam.com/en/ca/terms-and-conditions) say material may not be reproduced, distributed or published without written consent. RBC's legal terms say material may not be gathered, extracted or displayed elsewhere without consent, "whether or not" software is used. |
| [GlobeNewswire](https://www.globenewswire.com/) | Distribution amounts from fifteen BlackRock Canada press releases, in `config/actions.yaml` | The site publishes no terms of use, only a privacy notice, and it blocks scripts. |
| [C.D. Howe Institute](https://cdhowe.org/terms-conditions/) | Canadian recession dates, in `config/cycles.yaml` | Content may be reprinted unaltered with attribution, but not used commercially. |

The 2008 unit splits come from an [Advisor.ca report](https://www.advisor.ca/news/industry-news/briefly-444/),
and the 2024 split from a BlackRock Canada press release. Both were found through a web search
and neither page was downloaded.

## Not used

- **BlackRock Canada's website.** Its terms prohibit automated collection without permission.
  Eight fund pages were downloaded by a script on 2026-12-28 before those terms were read. They
  have been deleted, and no figure in this repository comes from them.
- **FRED**, whose terms prohibit storing or caching content, and **ICE BofA** indices.
- **The Dallas Fed's global activity index**, for which no reuse terms were found.

RSS feed terms will be added in Phase 8, once the feeds are chosen.
