"""Resolve and verify every data series (brief section 4.1). Exits 1 unless every anchor passes."""

import logging
import sys
from datetime import date

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from canmacro.config import ROOT, Config, MissingSecretError, SeriesSpec, load_config
from canmacro.config import load_local_env as load_env
from canmacro.data import (
    DataError,
    Description,
    anchors,
    calendar,
    coverage,
    equities,
    loaders,
    splice,
)
from canmacro.data.report import table, write_section

CHECK_DATES = ["2008-10-15", "2020-03-20", "2020-04-20", "2020-05-31", "2022-06-30", "2023-07-31"]
VERIFICATION = ROOT / "data" / "verification.md"
AVAILABILITY = ROOT / "data" / "availability.md"
OVERVIEW = ROOT / "data" / "series_overview.html"


def value_on(series: pd.Series, day: str, monthly: bool) -> str:
    stamp = pd.Timestamp(day)
    key = stamp.replace(day=1) if monthly else stamp
    return f"{series.loc[key]:.2f}" if key in series.index else "none"


def summary(
    name: str, series: pd.Series, label: Description, monthly: bool, show: bool
) -> list[str]:
    numbers = [f"{v:.2f}" for v in (series.min(), series.max(), series.mean(), series.iloc[-1])]
    numbers += [value_on(series, day, monthly) for day in CHECK_DATES]
    return [
        name,
        label.label,
        label.unit,
        label.frequency,
        f"{series.index[0]:%Y-%m-%d}",
        f"{series.index[-1]:%Y-%m-%d}",
        *(numbers if show else ["withheld"] * len(numbers)),
    ]


HEADER = ["Series", "Provider's label", "Unit", "Frequency", "First", "Last"]
HEADER += ["Min", "Max", "Mean", "Latest", *CHECK_DATES]


def load_macro(config: Config) -> tuple[dict[str, pd.Series], dict[str, Description], list[str]]:
    series, labels, problems = {}, {}, []
    for name, spec in config.series.series.items():
        try:
            labels[name] = loaders.DESCRIBE[spec.provider](spec.candidate_id)
            series[name] = loaders.load(name, spec, date.today(), unverified=True)
        except (DataError, MissingSecretError) as error:
            problems.append(f"{name}: {error}")
    return series, labels, problems


def align(series: pd.Series, spec: SeriesSpec | None, days: pd.DatetimeIndex) -> tuple[str, str]:
    """Return the aligned start date and the outcome, for the availability report."""
    monthly = spec is not None and spec.frequency == "monthly"
    lag = spec.publication_lag_days if spec else 0
    known = calendar.available_from(series, lag, monthly)
    try:
        if monthly:
            aligned = calendar.align_monthly(known.loc[days[0] - pd.Timedelta(days=45) :], days)
            return f"{aligned.index[0]:%Y-%m-%d}", f"aligned to {len(aligned)} month-ends"
        aligned = calendar.align_daily(known.loc[days[0] :], days)
        exact = aligned.index.isin(known.dropna().index)
        return f"{aligned.index[0]:%Y-%m-%d}", f"{int((~exact).sum())} days forward-filled"
    except DataError as error:
        return "", f"**FAIL** {error}"


def coverage_report(
    config: Config, spans: dict[str, tuple[pd.Timestamp, pd.Timestamp]], problems: list[str]
) -> str:
    """Common window of each study panel. Raises if the data no longer supports its start date."""
    series = {k: v for k, v in spans.items() if k in config.series.series}
    # Monthly series are carried until their next release, so only daily ones and prices
    # decide where the window ends.
    ends = max(last for _, last in series.values())
    series = {
        k: (first, last if config.series.series[k].frequency == "daily" else ends)
        for k, (first, last) in series.items()
    }
    rows = []
    panels = config.sectors.panels
    for label, panel in (("Primary", panels.primary), ("Secondary", panels.secondary)):
        tickers = config.sectors.panel_tickers(panel)
        w = coverage.window(series | {t: spans[t] for t in tickers}, config.cycles.recessions)
        if w.start.date() != panel.start:
            raise DataError(f"The {label} panel starts {w.start:%Y-%m-%d}, not {panel.start}")
        rows.append(
            (
                label,
                ", ".join(t.removesuffix(".TO") for t in tickers),
                f"{w.start:%Y-%m-%d}",
                f"{w.end:%Y-%m-%d}",
                f"{w.years:.1f}",
                w.limited_by,
                w.recessions,
                w.full_cycles,
            )
        )
    missing = "".join(f"\n\nNot included, because it was not retrieved: {p}" for p in problems)
    header = ["Panel", "Funds", "Start", "End", "Years", "Limited by", "Recessions", "Full cycles"]
    return (
        "## Study panels\n\nEvery headline result is reported on both. A panel's window is the "
        "time covered by all of its funds and every macro series. A full cycle "
        "runs from one peak to the next, or one trough to the next. Recession dates: "
        f"[{config.cycles.source}]({config.cycles.source_url}). {config.cycles.note}\n\n"
        + table(header, rows)
        + missing
    )


def policy_report(config: Config, macro: dict[str, pd.Series]) -> str:
    """List every policy rate change made outside the scheduled dates."""
    changes = anchors.policy_changes(macro["boc_policy_rate"])
    rows = []
    for move in config.announcements.inter_meeting:
        shown = changes.loc[pd.Timestamp(move.date) :].index[0]
        rows.append((move.date, f"{shown:%Y-%m-%d}", f"{changes[shown]:+.2f}", move.note))
    per_year = changes.groupby(pd.DatetimeIndex(changes.index).year).size()
    return (
        "## Policy rate changes between scheduled meetings\n\n"
        + table(["Announced", "First day in the data", "Change", "Note"], rows)
        + f"\n\nThe busiest year was {per_year.idxmax()}, with {per_year.max()} changes."
    )


def overview(panels: dict[str, pd.Series]) -> None:
    figure = make_subplots(rows=len(panels), cols=1, subplot_titles=list(panels))
    for row, series in enumerate(panels.values(), start=1):
        figure.add_trace(go.Scatter(x=series.index, y=series, line={"width": 1}), row=row, col=1)
    figure.update_layout(height=230 * len(panels), showlegend=False, template="plotly_white")
    figure.write_html(OVERVIEW, include_plotlyjs=True)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("yfinance").setLevel(logging.ERROR)
    load_env()
    config = load_config()
    macro, labels, problems = load_macro(config)
    specs = config.series.series

    rows = {
        shown: [
            summary(
                n,
                macro[n],
                labels[n],
                specs[n].frequency == "monthly",
                shown or specs[n].redistributable,
            )
            for n in macro
        ]
        for shown in (True, False)
    }
    results = anchors.check_all(macro, config.announcements)
    for key, item in specs.items():
        if item.history is not None and key in macro:
            parts = loaders.load_older(key, item), loaders.load_newer(key, item)
            measured = splice.seam(*parts, item.history)
            results += anchors.check_seam(key, item.history, measured)
    anchor_rows = [
        (r.series, r.anchor, r.observed, "pass" if r.passed else "**FAIL**") for r in results
    ]
    failed = sum(not r.passed for r in results)

    tickers = config.sectors.tickers()
    prices = equities.load_prices(
        equities.PROVIDERS[config.sectors.price_provider], tickers, config.corrections.corrections
    )
    days = calendar.master_calendar(prices[tickers[0]])

    spans: dict[str, tuple[pd.Timestamp, pd.Timestamp]] = {}
    availability = []
    for name, series, spec in [
        *((n, macro[n], specs[n]) for n in macro),
        *((t, prices[t].dropna(), None) for t in tickers),
    ]:
        start, outcome = align(series.rename(name), spec, days)
        first, last = (f"{d:%Y-%m-%d}" for d in (series.index[0], series.index[-1]))
        availability.append((name, first, last, len(series), start, outcome))
        if start:
            spans[name] = (pd.Timestamp(start), series.index[-1])
        failed += outcome.startswith("**FAIL**")
    window_text = coverage_report(config, spans, problems)

    status = f"{len(results)} anchors checked, {sum(not r.passed for r in results)} failed"
    notes = "".join(f"\n- Not retrieved: {p}" for p in problems)
    write_section(
        VERIFICATION,
        "anchors",
        f"## Anchors\n\nRun on {date.today()}: {status}.{notes}\n\n"
        + table(["Series", "Required anchor", "Observed", "Result"], anchor_rows),
    )
    write_section(
        VERIFICATION,
        "series",
        '## Resolved series\n\n"none" means the provider has no observation for that date. '
        '"withheld" marks values whose terms do not allow republication; the script prints '
        "them to the console.\n\n" + table(HEADER, rows[False]),
    )
    write_section(
        AVAILABILITY,
        "availability",
        f"# Data availability\n\nRun on {date.today()}. The master calendar is "
        f"{tickers[0]}'s {len(days)} trading days, {days[0]:%Y-%m-%d} to {days[-1]:%Y-%m-%d}.\n\n"
        + table(
            ["Series", "First", "Last", "Observations", "Aligned from", "Alignment"], availability
        ),
    )
    write_section(VERIFICATION, "window", window_text)
    write_section(VERIFICATION, "policy-rate", policy_report(config, macro))
    overview(macro | {t: prices[t].dropna() for t in tickers})

    print(table(HEADER, rows[True]))
    print()
    print(table(["Series", "Required anchor", "Observed", "Result"], anchor_rows))
    print()
    print(table(["Series", "First", "Last", "N", "Aligned from", "Alignment"], availability))
    print(f"\n{window_text}\n\n{policy_report(config, macro)}")
    print("\n".join(problems))
    return 1 if failed or problems else 0


if __name__ == "__main__":
    sys.exit(main())
