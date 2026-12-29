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
| [Yahoo](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html), via yfinance | ETF prices | **No** | The general terms prohibit automated access and redistribution without permission. yfinance is an unofficial client. The project owner has accepted this, provided it is disclosed, prices are cached, and raw prices are never committed. Only scripts contact Yahoo, never the app. Daily returns are treated like prices and are not committed, because they rebuild the adjusted prices apart from the starting level. |

Source notice: Source: Statistics Canada, Tables 10-10-0008-01, 10-10-0139-01, 14-10-0287-01 and
18-10-0004-01. Reproduced and distributed on an "as is" basis with the permission of Statistics
Canada.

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
