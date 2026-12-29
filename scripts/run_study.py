"""Measure sector responses to regimes and events, then save the results and a report."""

import logging
import sys
from datetime import date

import pandas as pd

from canmacro.app.components import charts, display
from canmacro.config import ROOT, Config, load_config, load_local_env
from canmacro.data import equities, loaders
from canmacro.data.report import table, write_section
from canmacro.features import study

RESAMPLES = 10_000
REPORT = ROOT / "data" / "regimes_and_events.md"
REFERENCES = ROOT / "data" / "reference_portfolios.md"
TIMELINE = ROOT / "data" / "regime_timeline.html"


def needed_series(config: Config) -> list[str]:
    composites = config.regimes.composites
    names = {i for c in composites.growth + composites.inflation for i in c.inputs}
    names |= {e.rule.series for e in config.events.events} & set(config.series.series)
    return sorted(names)


def markdown(frame: pd.DataFrame) -> str:
    return table([str(c) for c in frame.columns], frame.to_numpy().tolist())


def report(result: study.Study, config: Config) -> str:
    regimes = {r.id: r.label for r in config.regimes.regimes}
    events = {e.id: e.name for e in config.events.events}
    names, warn = display.sector_names(config), config.regimes.min_observations_warning
    meta = result.meta
    starts = {p: pd.Timestamp(getattr(config.sectors.panels, p).start) for p in study.PANELS}
    dated = result.episodes.assign(date=pd.to_datetime(result.episodes["date"]))
    listed = []
    for key, name in events.items():
        mine = dated[dated["id"] == key]["date"]
        dates = ", ".join(f"{d:%Y-%m-%d}" for d in mine) or "none"
        listed.append((name, len(mine), *(int((mine >= s).sum()) for s in starts.values()), dates))
    moved = meta["baseline_check"]
    assert isinstance(moved, dict)
    compared, changes = display.baseline_changes(result.robustness, regimes, names)

    def timing(kind: str, labels: dict[str, str]) -> str:
        said, moved = display.timing_check(result.robustness, kind, labels, names)
        return f"{said}\n\n{markdown(moved)}" if len(moved) else said

    by_horizon = result.event_response.groupby("horizon_months")
    power = "\n\n".join(
        f"**{h} months ahead.** {display.null_statement(rows, result.robustness, 'event')}"
        for h, rows in by_horizon
    ).replace("**1 months", "**1 month")

    def of(frame: pd.DataFrame, baseline: str) -> pd.DataFrame:
        return frame[frame["baseline"] == baseline]

    return f"""# Regimes and events

> {display.DISCLAIMER}

Data as of {meta["data_as_of"]}. Seed {meta["seed"]}, {meta["resamples"]:,} bootstrap resamples,
input hash `{meta["input_hash"]}`. {display.SAMPLE_NOTE}

{display.LAG_NOTE}

## Months in each regime

"Detectable" is the smallest true gap from XIC that this many months would detect 80% of the time
at 95% confidence.

{markdown(display.month_counts(result.counts, result.regime_response, regimes, names, warn))}

The regime changes this many times a year, with no smoothing: {meta["transitions_per_year"]}.
The chart is in `data/regime_timeline.html`.

## Sector returns in the month after each regime reading

{display.SAME_CLOSE_NOTE}

{display.null_statement(result.regime_response, result.robustness, "regime")}

{display.chance_note(result.regime_response, "regime")}

{markdown(display.headline(result.regime_response, names, regimes))}

### All sectors together

{display.POOLED_NOTE}

{markdown(display.pooled_effects(of(result.pooled_effects, study.MAIN), regimes))}

{markdown(display.joint_tests(of(result.joint_tests, study.MAIN)))}

{display.CLUSTER_NOTE}

### Check: trading at the next day's close

{timing("regime", regimes)}

{markdown(display.joint_tests(of(result.joint_tests, study.NEXT)))}

### Spread of outcomes by regime

{markdown(display.dispersion(result.regime_response, names, regimes))}

### Check: regime scores measured from 1986

This check was added after the first results. The 2001 start stays the main result. It moved
{moved["primary"]["months_moved"]} of {moved["primary"]["months"]} primary months to another regime
({moved["secondary"]["months_moved"]} of {moved["secondary"]["months"]} secondary), and added no
return observations. {len(changes)} of {compared} conclusions changed.

{markdown(changes) if len(changes) else ""}

{markdown(display.joint_tests(of(result.joint_tests, study.CHECK)))}

## Every event episode

Dates are the first trading day on which the event was known.

{table(["Event", "Since 2001", "Primary", "Secondary", "Dates"], listed)}

## Raw and effective episode counts

Raw counts every episode whose window has finished. Effective counts only those whose return
windows do not overlap, which is the real amount of evidence behind each average.

{markdown(display.effective_counts(result.event_response, events))}

## Sector returns after each event

{display.SAME_CLOSE_NOTE} {timing("event", events)}

{power}

{display.chance_note(result.event_response, "event")}

{markdown(display.headline(result.event_response, names, events))}

### Spread of outcomes by event

{markdown(display.dispersion(result.event_response, names, events))}
"""


def reference_report(result: study.Study) -> str:
    meta = result.meta
    costs = meta["costs"]
    assert isinstance(costs, dict)
    years = result.calendar_years
    yearly = [
        (int(row.iloc[0]), *(f"{value:.1f}%" for value in row.iloc[1:]))
        for _, row in years.iterrows()
    ]
    return f"""# Reference portfolios

> {display.DISCLAIMER}

Data as of {meta["data_as_of"]}, input hash `{meta["input_hash"]}`. No strategy has been tested, so
the trial count is 0. Net figures charge {costs["transaction_bps"]:.0f} basis points per unit of
one-way turnover.

{markdown(display.references(result.references))}

{display.METRIC_NOTE}

## Execution timing

{display.TIMING_NOTE}

{markdown(display.timing_gap(result.references, ["portfolio", "panel"]))}

Neither portfolio holds shorts. {display.short_note(costs)}

## Calendar-year returns before costs

{table([str(c) for c in years.columns], yearly)}
"""


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    load_local_env()
    config = load_config()
    specs = config.series.series
    macro = {n: loaders.load(n, specs[n], date.today()) for n in needed_series(config)}
    prices = equities.load_prices(
        equities.PROVIDERS[config.sectors.price_provider],
        config.sectors.tickers(),
        config.corrections.corrections,
    )
    result = study.run(config, macro, prices, RESAMPLES)
    study.save(result)
    write_section(REPORT, "study", report(study.load(), config))
    write_section(REFERENCES, "references", reference_report(study.load()))
    figure = charts.regime_timeline(
        study.load().months,
        config.regimes.regimes,
        config.cycles.recessions,
        {"Secondary panel starts": config.sectors.panels.secondary.start.isoformat()},
    )
    figure.write_html(TIMELINE, include_plotlyjs="cdn")
    print(f"Saved {study.RESULTS}, {REPORT}, {REFERENCES} and {TIMELINE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
