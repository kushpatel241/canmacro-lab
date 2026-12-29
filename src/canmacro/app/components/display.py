"""Wording and tables shared by the app and the written report."""

import pandas as pd

from canmacro.config import Config, ValidationConfig
from canmacro.validation import assessment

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
        for _, r in mine[mine["changed"].astype(bool)].iterrows():
            low, high = r["check_excess_low"], r["check_excess_high"]
            if r["panel"] == "primary" and (low > 0 or high < 0):
                same = mine[
                    (mine["panel"] == "primary") & (mine["horizon_months"] == r["horizon_months"])
                ]
                tested = int(same["check_excess_low"].notna().sum())
                nearest = min(abs(low), abs(high))
                text += (
                    f" {names[r['sector']]} after {labels[r['id']]} now excludes zero, by only "
                    f"{nearest:.2f} points on an interval {high - low:.2f} points wide. Of the "
                    f"{tested} primary results at this horizon, about {tested / 20:.1f} would do "
                    "that by chance. **It is not treated as a finding.**"
                )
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


def families_note(families: pd.Series, config: Config) -> str:
    """Which trial count judges which registered result."""
    built = "strategies built in the Lab, the live rule included"
    names = {config.validation.lab.family: built}
    each = ", ".join(
        f"{count} for {names.get(str(family), 'XIC above its average')}"
        for family, count in families.items()
    )
    return (
        f"A registered result is judged by its own family's count (N): {each}. A strategy you "
        "build here borrows all of them."
    )


MONTHLY_METRIC_NOTE = (
    "Returns are monthly, from one trade day to the next, and include distributions. CAGR uses "
    "calendar time. Volatility, Sharpe and Sortino are annualized with the square root of 12. The "
    "worst fall is measured between trade days, so it misses falls inside a month and looks "
    "smaller than the daily figure. Cash earns the Bank of Canada overnight target. Turnover "
    "adds up absolute weight changes, including the first purchase."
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


def verdict_box(test: pd.Series, marks: ValidationConfig, bps: float) -> str:
    """The plain-English verdict. A failing strategy is shown as failing."""
    summary = (
        f"In-sample Sharpe {test['in_sample_sharpe']:.2f} → out-of-sample "
        f"{test['out_of_sample_gross']:.2f}. After {bps:.0f}bp costs: "
        f"{test['out_of_sample_net']:.2f}. PBO = {test['pbo']:.2f}. "
        f"DSR vs benchmark = {test['benchmark_probability']:.2f} (DSR vs cash = "
        f"{test['cash_probability']:.2f}, not counted). **Verdict: {test['verdict']}.**"
    )
    market = (
        f"XIC bought and held had {test['benchmark_in_sample']:.2f} in-sample and "
        f"{test['benchmark_out_of_sample']:.2f} out-of-sample, so the strategy's lead went from "
        f"{test['in_sample_sharpe'] - test['benchmark_in_sample']:+.2f} to "
        f"{test['out_of_sample_net'] - test['benchmark_out_of_sample']:+.2f} after costs."
    )
    failed = [f"- Fails: {reason}." for reason in assessment.failures(test, marks)]
    rule = (
        f"*Registered strategy: all three tests decide. N = {test['benchmark_trials']} is its own "
        "registered count.*"
    )
    return "\n\n".join([rule, summary, market, "\n".join(failed)]).strip()


def _span(row: pd.Series, name: str, value: str, form: str) -> str:
    low, high = form.format(row[f"{name}_low"]), form.format(row[f"{name}_high"])
    return f"{form.format(row[value])} ({low} to {high})"


def sharpe_evidence(tests: pd.DataFrame) -> pd.DataFrame:
    """Out-of-sample net results with 95% intervals, both execution modes."""
    rows = []
    for _, t in tests.iterrows():
        clear = t["difference_low"] > 0 or t["difference_high"] < 0
        rows.append(
            {
                "Panel": t["panel"].capitalize(),
                "Execution": MODES[t["timing"]],
                "CAGR": _span(t, "cagr", "cagr", "{:.1f}%"),
                "Sharpe": _span(t, "sharpe", "out_of_sample_net", "{:.2f}"),
                "Sharpe minus XIC's": _span(t, "difference", "difference", "{:+.2f}"),
                "Difference": (
                    "distinguishable from zero"
                    if clear
                    else "not distinguishable from zero in this sample"
                ),
                "p-value (no better than XIC)": f"{t['p_value']:.3f}",
            }
        )
    return pd.DataFrame(rows)


MODES = {
    "next_close": "next_close (governs)",
    "same_close": "same_close (not achievable, comparison only)",
}


def degradation(tests: pd.DataFrame) -> pd.DataFrame:
    """In-sample and out-of-sample Sharpe ratios, with the drop spelled out."""
    return pd.DataFrame(
        {
            "Panel": t["panel"].capitalize(),
            "Execution": MODES[t["timing"]],
            "In-sample": f"{t['in_sample_sharpe']:.2f}",
            "Out-of-sample": f"{t['out_of_sample_gross']:.2f}",
            "Change": f"{t['out_of_sample_gross'] - t['in_sample_sharpe']:+.2f}",
            "Out-of-sample after costs": f"{t['out_of_sample_net']:.2f}",
            "XIC in-sample": f"{t['benchmark_in_sample']:.2f}",
            "XIC out-of-sample": f"{t['benchmark_out_of_sample']:.2f}",
        }
        for _, t in tests.iterrows()
    )


def overfitting(tests: pd.DataFrame) -> pd.DataFrame:
    """What PBO and the Deflated Sharpe Ratio rest on."""
    return pd.DataFrame(
        {
            "Panel": t["panel"].capitalize(),
            "Execution": MODES[t["timing"]],
            "PBO": f"{t['pbo']:.2f}",
            "Splits": f"{t['pbo_splits']:,}",
            "Best past setting: past Sharpe": f"{t['winner_in_sample']:.2f}",
            "Same setting: Sharpe on the other half": f"{t['winner_out_of_sample']:.2f}",
        }
        for _, t in tests.iterrows()
    )


def deflated(tests: pd.DataFrame, extra: int = 0) -> pd.DataFrame:
    """Both Deflated Sharpe Ratios. `extra` adds the trials run in this browser session."""
    rows = []
    for _, t in tests.iterrows():
        for title, found in (
            ("DSR vs benchmark (counts)", assessment.deflated_from(t, "benchmark")),
            ("DSR vs cash (shown only)", assessment.deflated_from(t, "cash")),
        ):
            line = {
                "Panel": t["panel"].capitalize(),
                "Execution": MODES[t["timing"]],
                "Measure": title,
                "Best lookback": f"{t['best_lookback']} days",
                "Its Sharpe": f"{found.sharpe:.2f}",
                "Expected from luck": f"{found.threshold:.2f}",
                "Trials (N)": str(found.trials),
                "Result": f"{found.probability:.2f}",
            }
            if extra:
                more = found.with_more_trials(extra)
                line["N with this session"] = f"{more.trials} (not persisted)"
                line["Result with this session"] = f"{more.probability:.2f}"
            rows.append(line)
    return pd.DataFrame(rows)


def periods(found: pd.DataFrame) -> pd.DataFrame:
    """What the calendar alone does to in-sample and out-of-sample Sharpe ratios."""
    names = {
        "chosen": "Lookback chosen each year",
        "fixed": "Same lookback throughout, average of all",
        "benchmark": "XIC buy and hold",
    }
    rows = []
    for _, r in found[found["timing"] == "next_close"].iterrows():
        calm = f"{r['in_sample_calm']:.2f}" if r["crisis_share"] else "n/a (starts later)"
        rows.append(
            {
                "Panel": r["panel"].capitalize(),
                "Series": names[r["series"]],
                "In-sample": f"{r['in_sample']:.2f}",
                "In-sample without 2008-09": calm,
                "Out-of-sample": f"{r['out_of_sample']:.2f}",
                "Change": f"{r['out_of_sample'] - r['in_sample']:+.2f}",
            }
        )
    return pd.DataFrame(rows)


def periods_note(found: pd.DataFrame, panel: str) -> str:
    """Compares the change in the chosen rule with the change in rules that are never re-chosen."""
    mine = found[(found["panel"] == panel) & (found["timing"] == "next_close")]
    chosen, fixed, market = (
        mine[mine["series"] == name].iloc[0] for name in ("chosen", "fixed", "benchmark")
    )

    def change(r: pd.Series) -> float:
        return float(r["out_of_sample"] - r["in_sample"])

    text = (
        f"**{panel.capitalize()} panel.** All {chosen['windows']} training windows start on "
        f"{chosen['training_from']}. Testing runs from {chosen['tested_from']} to "
        f"{chosen['tested_to']}, and later training windows also contain earlier testing years. "
        f"Held fixed throughout, {fixed['rose']} of {fixed['members']} "
        f"lookbacks had a higher Sharpe ratio in the testing years, by {change(fixed):+.2f} on "
        f"average. Nothing is chosen there, so that is the calendar. The yearly choice changed by "
        f"{change(chosen):+.2f}, which is {change(chosen) - change(fixed):+.2f} relative to the "
        "fixed rules. That is how much its lead over them shrank, not a sign that it fell behind: "
        f"the lead was {chosen['in_sample'] - fixed['in_sample']:+.2f} in training and "
        f"{chosen['out_of_sample'] - fixed['out_of_sample']:+.2f} in testing."
    )
    if chosen["crisis_share"] and all(change(r) > 0 for r in (chosen, fixed, market)):

        def explained(r: pd.Series) -> str:
            return f"{100 * (r['in_sample_calm'] - r['in_sample']) / change(r):.0f}%"

        text += (
            f" 2008 and 2009 are in every training window, {chosen['crisis_share']:.0f}% of the "
            f"average window, and in no testing year. Leaving them out closes {explained(market)} "
            f"of the gap for XIC, {explained(fixed)} for the fixed rules and {explained(chosen)} "
            "for the yearly choice."
        )
    return text


REGISTERED_RULE = (
    "**Rule used below: registered strategy.** All three tests decide: the bootstrap, PBO and the "
    "Deflated Sharpe against XIC. The Deflated Sharpe counts here because its trial count is this "
    "strategy family's own, read from the committed registry. For a session strategy it does not."
)
SELECTION_TITLE = "Picking the best past setting looked better than it was"


def selection_note(found: pd.DataFrame) -> str:
    """The lead of the yearly choice over a typical fixed lookback, before and after choosing."""
    rows = found[found["timing"] == "next_close"]
    said = []
    for panel in assessment.PANELS:
        mine = rows[rows["panel"] == panel]
        chosen, fixed = (mine[mine["series"] == s].iloc[0] for s in ("chosen", "fixed"))
        before = chosen["in_sample"] - fixed["in_sample"]
        after = chosen["out_of_sample"] - fixed["out_of_sample"]
        low, high = chosen["lead_low"], chosen["lead_high"]
        clear = "" if low > 0 or high < 0 else ", not distinguishable from zero in this sample"
        said.append(
            f"- **{panel.capitalize()} panel:** a lead of {before:.2f} beforehand, {after:.2f} "
            f"afterwards ({low:+.2f} to {high:+.2f}{clear})."
        )
    return (
        f"**{SELECTION_TITLE}.** Each year the example rule switched to whichever moving average "
        "had worked best so far. In the years used to choose, the pick was well ahead of an "
        "average setting left alone. In the years that followed, that lead shrank:\n\n"
        + "\n".join(said)
        + "\n\nThe pick did not do worse than an average setting. But a good past result, picked "
        "from many, overstated what came next. Leads are in Sharpe ratio, with 95% intervals."
    )


RISK_NOTE = (
    "**Read the two comparisons with XIC together.** The Deflated Sharpe against the benchmark "
    "looks at return only, so it gives no credit for taking less risk. The bootstrap test compares "
    "Sharpe ratios, so it does. A rule that is sometimes in cash cannot be judged fairly on either "
    "one alone."
)


def sample_metrics(measured: pd.DataFrame, panel: str) -> pd.DataFrame:
    """Every metric for one panel in the governing mode, gross and net."""
    mine = measured[(measured["panel"] == panel) & (measured["timing"] == "next_close")]
    return pd.DataFrame(
        {
            "Sample": r["sample"].capitalize(),
            "Portfolio": {"strategy": "Strategy", "benchmark": "XIC buy and hold"}.get(
                r["portfolio"], "Equal-weight sectors"
            ),
            "Costs": r["costs"].capitalize(),
            **{
                title: "n/a" if pd.isna(r[key]) else form.format(r[key])
                for key, (title, form) in METRICS.items()
            },
        }
        for _, r in mine.iterrows()
    )


def folds(found: pd.DataFrame, panel: str) -> pd.DataFrame:
    """Every walk-forward choice in the governing mode, and how it then did."""
    mine = found[(found["panel"] == panel) & (found["timing"] == "next_close")]
    return pd.DataFrame(
        {
            "Chosen at the close of": f["decided"],
            "Held to": f["ends"],
            "Lookback": f"{f['lookback_days']} days",
            "Sharpe before": f"{f['training_sharpe']:.2f}",
            "XIC before": f"{f['training_benchmark']:.2f}",
            "Sharpe after": f"{f['test_sharpe']:.2f}",
            "XIC after": f"{f['test_benchmark']:.2f}",
        }
        for _, f in mine.iterrows()
    )


def variants(found: pd.DataFrame) -> pd.DataFrame:
    """All lookbacks over the whole period, net, in the governing mode."""
    mine = found[found["timing"] == "next_close"]
    table = mine.pivot_table(
        index="lookback_days",
        columns="panel",
        values=["sharpe", "cagr", "switches_per_year", "turnover"],
    )
    forms = {
        "sharpe": ("Sharpe", "{:.2f}"),
        "cagr": ("CAGR", "{:.1f}%"),
        "switches_per_year": ("switches a year", "{:.1f}"),
        "turnover": ("turnover a year", "{:.1f}"),
    }
    return pd.DataFrame(
        {
            "Lookback": f"{days} days",
            **{
                f"{panel.capitalize()}: {title}": form.format(row[key, panel])
                for panel in ("primary", "secondary")
                for key, (title, form) in forms.items()
            },
        }
        for days, row in table.iterrows()
    )


TREND_RULE = (
    "Hold XIC when its total-return price is above its own moving average at the month-end close, "
    "otherwise hold cash. The lookback is chosen once a year from 30 candidates, using only the "
    "past. This rule was picked because it is simple, to exercise the tests. It is not a "
    "recommendation."
)
PRICE_SIGNAL_NOTE = (
    "This rule reads the closing price itself, so trading at that same close is impossible."
)
TRIAL_NOTE = (
    "Every configuration ever evaluated is counted in an append-only file, which is checked "
    "against its own git history. **A higher count lowers the Deflated Sharpe Ratio**, because the "
    "best of many tries looks good by luck alone. The trials here are close variants of one rule, "
    "not independent ones, so counting them all is cautious."
)
CASH_NOTE = (
    "**Why DSR vs cash can pass while the strategy fails:** it only asks whether the rule beat "
    "cash, and a rule that often holds XIC does that whenever XIC rises. DSR vs benchmark asks "
    "whether it earned more than XIC, which is the question here. That version does not credit "
    "lower risk; the bootstrap test, which compares Sharpe ratios, does."
)
SESSION_WARNING = (
    "**Every strategy you test raises the bar for statistical significance, and this count resets "
    "when the app restarts.** It also resets when you reload the page, so it understates what "
    "has been tried. Only the committed registry counts towards a reported result."
)
WALK_NOTE = (
    "In-sample is the average, over the yearly choices, of the Sharpe ratio the chosen lookback "
    "had shown up to then. Out-of-sample is one portfolio joined from what each choice earned "
    "afterwards. The two cover different years, so XIC is shown for the same periods. Both are "
    "before costs unless marked."
)
