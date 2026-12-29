"""Wording and tables shared by the app and the written report."""

import pandas as pd

from canmacro.config import Config

DISCLAIMER = (
    "**Not investment advice.** This is a research project about past sector behaviour. "
    "It recommends nothing."
)
SAMPLE_NOTE = (
    "The primary panel has two Canadian recessions and one complete cycle; the secondary has one "
    "recession and no complete cycle. The secondary sits inside the primary, so agreement between "
    "them is a check on stability, not independent confirmation. Results are indicative, not "
    "established."
)
LAG_NOTE = (
    "Publication lags approximate what was known at the time. Later revisions are still in the "
    "history, so this is not true point-in-time data."
)
PANEL_LABELS = {"primary": "Primary (from 2005-12)", "secondary": "Secondary (from 2012-01)"}


def ranged(row: pd.Series, name: str, unit: str = "%", signed: bool = True) -> str:
    """A point estimate with its 95% interval."""
    sign = "+" if signed else ""
    text = f"{row[name]:{sign}.2f}{unit}"
    if pd.isna(row[f"{name}_low"]):
        return f"{text} (no interval)"
    return f"{text} ({row[f'{name}_low']:{sign}.2f} to {row[f'{name}_high']:{sign}.2f})"


def sector_names(config: Config) -> dict[str, str]:
    return {
        s.ticker: f"{name.replace('_', ' ').capitalize()} ({s.ticker.removesuffix('.TO')})"
        for name, s in config.sectors.sectors.items()
    }


def annualized(percent: float, months: int) -> float:
    """The same gap compounded over a year."""
    return float(100 * ((1 + percent / 100) ** (12 / months) - 1))


def gap_text(percent: float, months: int) -> str:
    """A gap over the return window with its annual equivalent."""
    over = "a month" if months == 1 else f"over {months} months"
    if months == 12:
        return f"{percent:.2f}% a year"
    return f"{percent:.2f}% {over} ({annualized(percent, months):.0f}% a year)"


def null_statement(responses: pd.DataFrame, what: str) -> str:
    """The headline: what this sample can detect, stated with the result it qualifies."""
    clear, tested = _clear(responses, "primary")
    mine = responses[(responses["panel"] == "primary") & responses["detectable"].notna()]
    months = int(mine["horizon_months"].iloc[0])
    low, high = (gap_text(mine["detectable"].agg(f), months) for f in ("min", "max"))
    # The best event tests can detect gaps of 3-5% a year, so "all" would be untrue there.
    reach = "effects" if what == "regime" else "most effects"
    outcome = "none is" if clear == 0 else f"{clear} is" if clear == 1 else f"{clear} are"
    return (
        f"**At this sample size, {reach} of a plausible magnitude are undetectable.** To be found "
        "80% of the time, a sector would have to beat or trail XIC by at least "
        f"**{low}** in the best-measured case and **{high}** in the worst. Of {tested} "
        f"primary-panel {what} results, {outcome} distinguishable from zero. That reflects the "
        f"size of the sample. It is not evidence that the {what} has no effect."
    )


def headline(
    responses: pd.DataFrame, names: dict[str, str], labels: dict[str, str]
) -> pd.DataFrame:
    """One line per result, with the two panels side by side and never combined."""
    rows = []
    single = len(set(responses["horizon_months"])) == 1
    # Regimes are followed for one month, so their windows never overlap.
    overlapping = bool((responses["count"] != responses["separate"]).any())
    counted = "raw / effective n" if overlapping or not single else "n"
    for _, pair in responses.groupby(["id", "horizon_months", "sector"], sort=False):
        first = pair.iloc[0]
        line = {"Condition": labels[first["id"]], "Sector": names[first["sector"]]}
        if not single:
            line["Months ahead"] = first["horizon_months"]
        for panel in ("primary", "secondary"):
            title = panel.capitalize()
            found = pair[pair["panel"] == panel]
            if found.empty:
                line |= {f"{title}: excess return": "not in this panel", f"{title}: {counted}": "0"}
                line |= {f"{title}: result": "not in this panel", f"{title}: detectable gap": "n/a"}
                continue
            r = found.iloc[0]
            weak = " ⚠" if r["separate"] < 24 else ""
            count = f"{r['count']} / {r['separate']}" if "raw" in counted else f"{r['count']}"
            line |= {
                f"{title}: excess return": ranged(r, "excess"),
                f"{title}: {counted}": f"{count}{weak}",
                f"{title}: result": r["verdict"],
                f"{title}: detectable gap": "n/a"
                if pd.isna(r["detectable"])
                else gap_text(r["detectable"], int(r["horizon_months"])),
            }
        note = "" if pd.isna(first["stable_note"]) else str(first["stable_note"])
        line["Stable across panels"] = f"{first['stable']}: {note}" if note else first["stable"]
        rows.append(line)
    return pd.DataFrame(rows)


def effective_counts(responses: pd.DataFrame, labels: dict[str, str]) -> pd.DataFrame:
    """Raw and non-overlapping episode counts for every event, horizon and panel."""
    one = responses.drop_duplicates(["id", "horizon_months", "panel"])
    rows = []
    for (event, months), pair in one.groupby(["id", "horizon_months"], sort=False):
        line = {"Event": labels[str(event)], "Months ahead": months}
        for panel in ("primary", "secondary"):
            mine = pair[pair["panel"] == panel]
            for title, column in (("raw", "count"), ("effective", "separate")):
                line[f"{panel.capitalize()}: {title}"] = int(mine[column].sum())
        rows.append(line)
    return pd.DataFrame(rows)


def dispersion(
    responses: pd.DataFrame, names: dict[str, str], labels: dict[str, str]
) -> pd.DataFrame:
    """Everything a mean hides, for each result and panel."""
    return pd.DataFrame(
        {
            "Condition": labels[r["id"]],
            "Sector": names[r["sector"]],
            "Months ahead": r["horizon_months"],
            "Panel": r["panel"].capitalize(),
            "Raw / effective n": f"{r['count']} / {r['separate']}",
            "Mean total return": ranged(r, "total"),
            "Median excess": ranged(r, "median"),
            "Std dev of excess": ranged(r, "deviation", signed=False),
            "Min": f"{r['min']:+.1f}%",
            "Max": f"{r['max']:+.1f}%",
            "Beat XIC": ranged(r, "hit_rate", signed=False),
            "Failed to beat XIC": f"{r['failure_rate']:.0f}%",
        }
        for _, r in responses.iterrows()
    )


def month_counts(
    counts: pd.DataFrame,
    responses: pd.DataFrame,
    labels: dict[str, str],
    names: dict[str, str],
    warn: int,
) -> pd.DataFrame:
    """Months per regime and the smallest monthly difference those months could detect."""
    rows = []
    for _, c in counts.iterrows():
        found = responses[(responses["id"] == c["id"]) & (responses["panel"] == c["panel"])]
        line = {
            "Panel": c["panel"].capitalize(),
            "Regime": labels[c["id"]],
            "Months": f"{c['months']}{' ⚠ under ' + str(warn) if c['months'] < warn else ''}",
            "Share": f"{c['share']:.0f}%",
            "Separate spells": c["spells"],
        }
        for ticker in dict.fromkeys(responses["sector"]):
            mine = found[found["sector"] == ticker]["detectable"].dropna()
            line[f"Detectable: {names[ticker]}"] = gap_text(mine.iloc[0], 1) if len(mine) else "n/a"
        rows.append(line)
    return pd.DataFrame(rows)


def _clear(responses: pd.DataFrame, panel: str) -> tuple[int, int]:
    """Results whose interval excludes zero, and results with an interval, in one panel."""
    mine = responses[(responses["panel"] == panel) & responses["excess_low"].notna()]
    return int(((mine["excess_low"] > 0) | (mine["excess_high"] < 0)).sum()), len(mine)


def chance_note(responses: pd.DataFrame, what: str) -> str:
    """Put the number of apparent findings beside the number luck would produce."""
    parts = []
    for panel in ("primary", "secondary"):
        clear, tested = _clear(responses, panel)
        parts.append(f"{clear} of {tested} in the {panel} panel")
    return (
        f"Of the {what} results with an interval, the interval excludes zero for "
        f"{' and '.join(parts)}. About 1 in 20 would do so by luck alone if no relationship "
        "existed, so isolated findings are weak evidence."
    )


def pooled_effects(effects: pd.DataFrame, labels: dict[str, str]) -> pd.DataFrame:
    """The average sector's excess return in each regime, panels side by side."""
    rows = []
    for regime, label in labels.items():
        pair = effects[effects["regime"] == regime]
        line = {"Regime": label}
        for _, e in pair.iterrows():
            title = e["panel"].capitalize()
            line |= {
                f"{title}: average sector": f"{e['value']:+.2f}% ({e['low']:+.2f} to "
                f"{e['high']:+.2f})",
                f"{title}: months": e["months"],
                f"{title}: result": e["verdict"],
                f"{title}: detectable gap": gap_text(e["detectable"], 1),
                f"{title}: wider interval from": f"clustering by {e['basis']}",
            }
        rows.append(line)
    return pd.DataFrame(rows)


def joint_tests(tests: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Null hypothesis": t["question"],
            "Panel": t["panel"].capitalize(),
            "F": f"{t['statistic']:.2f} ({t['restrictions']}, {t['freedom']})",
            "p-value": f"{t['p_value']:.3f}",
            "Result": t["verdict"],
            "Typical effect detectable": gap_text(t["detectable"], 1),
        }
        for _, t in tests.iterrows()
    )


POOLED_NOTE = (
    "The first table gives every sector the same response, so it shows only whether the *average* "
    "sector beats XIC in a regime. Opposite responses cancel in it: if energy gains while "
    "financials lose, it sees nothing. The test that **no sector's excess return depends on the "
    "regime** lets each sector respond in its own way, so nothing cancels. That is the one that "
    "bears on this project's question. Its detectable size is a typical effect spread across all "
    "sectors and regimes. An effect confined to a volatile sector, such as energy, would have to "
    "be larger."
)


def robustness_changes(
    robustness: pd.DataFrame, labels: dict[str, str], names: dict[str, str]
) -> pd.DataFrame:
    """Only the results whose conclusion depends on the baseline."""
    changed = robustness[robustness["changed"].astype(bool)]
    return pd.DataFrame(
        {
            "Regime": labels[r["id"]],
            "Sector": names[r["sector"]],
            "Panel": r["panel"].capitalize(),
            "2001 baseline (main)": f"{ranged(r, 'main_excess')}: {r['main_verdict']}",
            "1986 baseline (check)": f"{ranged(r, 'check_excess')}: {r['check_verdict']}",
        }
        for _, r in changed.iterrows()
    )


METRICS = {
    "cagr": ("CAGR", "{:.2f}%"),
    "volatility": ("Volatility", "{:.1f}%"),
    "sharpe": ("Sharpe", "{:.2f}"),
    "sortino": ("Sortino", "{:.2f}"),
    "max_drawdown": ("Max drawdown", "{:.1f}%"),
    "calmar": ("Calmar", "{:.2f}"),
    "hit_rate": ("Months ahead of XIC", "{:.0f}%"),
    "turnover": ("Turnover a year", "{:.2f}x"),
    "cost_bps": ("Costs a year", "{:.1f} bp"),
}
METRIC_NOTE = (
    "Returns are daily and include distributions. CAGR uses calendar time. Volatility, Sharpe and "
    "Sortino are annualized with the square root of 252. The risk-free rate is the Bank of Canada "
    "overnight target divided by 252, which approximates overnight compounding; cash earns it too. "
    "Turnover adds up absolute weight changes, including the first purchase. *Months ahead of XIC* "
    "is the share of full calendar months with a higher return than XIC."
)


def references(found: pd.DataFrame) -> pd.DataFrame:
    """Reference portfolios, gross and net next to each other."""
    return pd.DataFrame(
        {
            "Portfolio": r["portfolio"],
            "Panel": f"{r['panel'].capitalize()}, from {r['opened']}",
            "Costs": r["costs"].capitalize(),
            **{
                title: "n/a" if pd.isna(r[key]) else form.format(r[key])
                for key, (title, form) in METRICS.items()
            },
        }
        for _, r in found.iterrows()
    )
