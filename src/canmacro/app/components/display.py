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


def null_statement(responses: pd.DataFrame, robustness: pd.DataFrame, what: str) -> str:
    """The headline: what this sample can detect, stated with the results it qualifies."""
    clear, tested = _clear(responses, "primary")
    mine = responses[(responses["panel"] == "primary") & responses["detectable"].notna()]
    months = int(mine["horizon_months"].iloc[0])
    low, high = (gap_text(mine["detectable"].agg(f), months) for f in ("min", "max"))
    keys = ["id", "horizon_months", "sector", "panel"]
    late = robustness[(robustness["check"] == "next close") & (robustness["kind"] == what)]
    late = late.merge(mine[keys], on=keys)
    found_late = int(late["check_verdict"].str.contains("above zero|below zero").sum())
    # The best event tests can detect gaps of 3-5% a year, so "all" would be untrue there.
    reach = "effects" if what == "regime" else "most effects"

    def number(n: int) -> str:
        return "none is" if n == 0 else f"{n} is" if n == 1 else f"{n} are"

    return (
        f"**At this sample size, {reach} of a plausible magnitude are undetectable.** To be found "
        "80% of the time, a sector would have to beat or trail XIC by at least "
        f"**{low}** in the best-measured case and **{high}** in the worst. Of {tested} "
        f"primary-panel {what} results, {number(clear)} distinguishable from zero when bought at "
        f"the signal day's close, and **{number(found_late)} at the next day's close, which "
        f"governs**. Luck alone would produce about {tested / 20:.1f}. That reflects the size of "
        f"the sample. It is not evidence that the {what} has no effect."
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
            by_sector = "undefined"
            if not pd.isna(e["error_both"]):
                by_sector = f"{e['low_both']:+.2f} to {e['high_both']:+.2f}"
            line |= {
                f"{title}: average sector": f"{e['value']:+.2f}% ({e['low']:+.2f} to "
                f"{e['high']:+.2f})",
                f"{title}: months": e["months"],
                f"{title}: result": e["verdict"],
                f"{title}: detectable gap": gap_text(e["detectable"], 1),
                f"{title}: sector-clustered interval (unreliable, "
                f"{e['sector_clusters']} clusters)": by_sector,
            }
        rows.append(line)
    return pd.DataFrame(rows)


CLUSTER_NOTE = (
    "Results use standard errors clustered by month: 251 clusters in the primary panel and 178 in "
    "the secondary are enough. The sector-clustered interval, clustered by month and sector, is a "
    "conservative sensitivity. It is unreliable, because three or four sectors are far fewer "
    "clusters than the method needs, and it decides nothing. Where it is undefined, the estimated "
    "variance was not positive, which is a symptom of the same problem. The joint tests cluster by "
    "month. PREREGISTRATION.md records when and why month clustering became the primary choice."
)
SAME_CLOSE_NOTE = (
    "**Execution:** these returns start at the close of the signal day (`same_close`), so they "
    "assume execution in the closing auction on the signal date."
)


def timing_check(
    robustness: pd.DataFrame, kind: str, labels: dict[str, str], names: dict[str, str]
) -> tuple[str, pd.DataFrame]:
    """What changes when every return starts one trading day later."""
    mine = robustness[(robustness["check"] == "next close") & (robustness["kind"] == kind)]
    changed = changes(mine, labels, names, "Next close (governs)")
    text = (
        f"Waiting for the next day's close (`next_close`) changes {len(changed)} of {len(mine)} "
        f"{kind} conclusions."
    )
    if len(changed):
        text += " Where they differ, the next-close result governs."
    return text, changed


def short_note(costs: dict[str, float]) -> str:
    """Must appear wherever a portfolio holds a short position."""
    return (
        f"Short positions pay {costs['borrow_percent']:.1f}% a year to borrow, and the cash they "
        f"raise earns {costs['short_rebate_percent']:.0f}% of the risk-free rate. A higher rebate, "
        "as large institutions receive, would flatter any strategy that shorts."
    )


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


def changes(
    compared: pd.DataFrame, labels: dict[str, str], names: dict[str, str], check: str
) -> pd.DataFrame:
    """Only the results whose conclusion depends on the check."""
    return pd.DataFrame(
        {
            "Condition": labels[r["id"]],
            "Sector": names[r["sector"]],
            "Months ahead": r["horizon_months"],
            "Panel": r["panel"].capitalize(),
            "Main result": f"{ranged(r, 'main_excess')}: {r['main_verdict']}",
            check: f"{ranged(r, 'check_excess')}: {r['check_verdict']}",
        }
        for _, r in compared[compared["changed"].astype(bool)].iterrows()
    )


def baseline_changes(
    robustness: pd.DataFrame, labels: dict[str, str], names: dict[str, str]
) -> tuple[int, pd.DataFrame]:
    mine = robustness[robustness["check"] == "1986 baseline"]
    return len(mine), changes(mine, labels, names, "1986 baseline (check)")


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
    """Reference portfolios in the governing mode, gross and net next to each other."""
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
        for _, r in found[found["timing"] == "next_close"].iterrows()
    )


TIMING_NOTE = (
    "**Execution:** a signal known at one day's close is traded at the next day's close "
    "(`next_close`), and that mode governs. `same_close` would assume execution in the closing "
    "auction on the signal date. It is shown only so that the gap is visible, over the same days."
)


def timing_gap(found: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Net results in both execution modes, and the difference."""
    net = found[found["costs"] == "net"]
    late = net[net["timing"] == "next_close"]
    pairs = late.merge(net[net["timing"] == "same_close"], on=by, suffixes=("", "_same"))
    return pd.DataFrame(
        {
            **{b.capitalize(): str(r[b])[:1].upper() + str(r[b])[1:] for b in by},
            "CAGR, next_close (governs)": f"{r['cagr']:.2f}%",
            "CAGR, same_close": f"{r['cagr_same']:.2f}%",
            "Gap": f"{r['cagr_same'] - r['cagr']:+.2f} points",
            "Sharpe, next_close (governs)": f"{r['sharpe']:.3f}",
            "Sharpe, same_close": f"{r['sharpe_same']:.3f}",
        }
        for _, r in pairs.iterrows()
    )
