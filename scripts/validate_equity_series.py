"""Price provider gate. Corporate actions must match the issuer's record (hard gate), and
every gap to the issuer's NAV returns must be explained (soft check).

The issuer's return figures may not be republished. They appear only on the console and in
LOCAL_REPORT, which git ignores. The public report gives the outcome without any figure, or
any gap from which a figure could be worked out."""

import logging
import sys
from datetime import date

from canmacro.backtest import references
from canmacro.config import ROOT, load_config
from canmacro.data import equities, integrity, issuer, loaders
from canmacro.data.report import table, write_section

LOCAL_REPORT = ROOT / "data" / "reference" / "price_gate.local.md"


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    config = load_config()
    published = issuer.load_published()
    provider = equities.PROVIDERS[config.sectors.price_provider]
    corrections = [c for c in config.corrections.corrections if c.provider == provider.name]
    tickers = config.sectors.tickers()

    reported = equities.load_history(provider, tickers)
    found = equities.adjustments(reported)
    prices = equities.correct(reported, provider.name, corrections).total_return

    splits = integrity.check_splits(found, config.actions, corrections, tickers)
    paid = integrity.check_distributions(reported, config.actions)
    hard = [*splits, *integrity.check_unlisted(reported, found), *paid]
    verified = {v.ticker for v in paid if v.passed}
    soft = issuer.compare(prices, published, verified, config.sectors.max_nav_gap)

    benchmark, cash = config.sectors.benchmark.ticker, config.costs.risk_free_series
    rate = loaders.load(cash, config.series.series[cash], date.today())
    engine = references.matches_issuer(config, prices[benchmark].dropna(), rate, published)
    engine_table = table(
        ["Window", f"Within {references.ISSUER_TOLERANCE} points a year"],
        [(f"{years}y", "pass" if ok else "**FAIL**") for years, ok in engine.items()],
    )

    broken, unexplained = sum(not v.passed for v in hard), sum(not r.passed for r in soft)
    hard_table = table(
        ["Ticker", "Date", "Check", "Finding", "Result"],
        [(v.ticker, v.date, v.event, v.finding, "pass" if v.passed else "**FAIL**") for v in hard],
    )
    private_table = table(
        ["Ticker", "Window", "Provider %", "Issuer NAV %", "Gap", "Attribution"],
        [
            (
                r.ticker,
                f"{r.years}y",
                f"{r.provider:.2f}",
                f"{r.issuer:.1f}",
                f"{r.gap:+.2f}",
                r.reason if r.passed else f"**{r.reason}**",
            )
            for r in soft
        ],
    )
    public_table = table(
        ["Ticker", "Window", "Attribution", "Result"],
        [(r.ticker, f"{r.years}y", r.reason, "pass" if r.passed else "**FAIL**") for r in soft],
    )
    fixes = table(
        ["Ticker", "Date", "Wrong factor", "Issuer evidence", "Fix"],
        [
            (
                c.ticker,
                c.date,
                c.reported_factor,
                f"{c.issuer_evidence} [Source]({c.source_url})",
                c.fix,
            )
            for c in corrections
        ],
    )
    body = f"""## Price provider: {provider.name}

### Hard gate: corporate actions

**{"FAILED" if broken else "Passed"}:** {len(hard) - broken} of {len(hard)} checks pass.

Every split the provider reports is compared with the issuer's published record. "Unlisted"
looks for adjustments the provider made without reporting them. Cash distributions are checked
for one year only, so older ones are covered by the return comparison below and not one by one.

{hard_table}

### Corrections applied

{fixes}

### Soft check: returns against the issuer's NAV

**{"FAILED" if unexplained else "Passed"}:** {len(soft) - unexplained} of {len(soft)} gaps are
explained, and each must be under {config.sectors.max_nav_gap} points a year.

The series were validated against the issuer's published NAV total returns to {published.as_of},
after corrections. The figures were read on {published.captured} from the product pages linked
below. Their terms bar republication, so neither the figures nor the size of any gap appears
here. Attribution is by elimination, not by measuring the premium or discount. The optional
funds have no issuer figures on record, so only the hard gate covers them.

{public_table}

### Backtest engine: {benchmark} bought and held

**{"Passed" if all(engine.values()) else "FAILED"}:** the engine's CAGR before costs is compared
with the issuer's published return.

{engine_table}

Product pages: {", ".join(f"[{t}]({f.source_url})" for t, f in published.funds.items())}
"""
    write_section(ROOT / "data" / "verification.md", "price-gate", body)
    LOCAL_REPORT.write_text(private_table + "\n", encoding="utf-8")
    print(body)
    print(private_table)
    return 1 if broken or unexplained or not all(engine.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
