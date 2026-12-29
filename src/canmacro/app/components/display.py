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


def headline(
    responses: pd.DataFrame, names: dict[str, str], labels: dict[str, str]
) -> pd.DataFrame:
    """One line per result, with the two panels side by side and never combined."""
    rows = []
    for _, pair in responses.groupby(["id", "horizon_months", "sector"], sort=False):
        first = pair.iloc[0]
        line = {
            "Condition": labels[first["id"]],
            "Sector": names[first["sector"]],
            "Months ahead": first["horizon_months"],
        }
        for panel in ("primary", "secondary"):
            title = panel.capitalize()
            found = pair[pair["panel"] == panel]
            if found.empty:
                line |= {f"{title}: excess return": "not in this panel", f"{title}: n": "0"}
                line |= {f"{title}: result": "not in this panel"}
                continue
            r = found.iloc[0]
            weak = " ⚠" if r["separate"] < 24 else ""
            separate = "" if r["separate"] == r["count"] else f" ({r['separate']} separate)"
            line |= {
                f"{title}: excess return": ranged(r, "excess"),
                f"{title}: n": f"{r['count']}{separate}{weak}",
                f"{title}: result": r["verdict"],
            }
        note = "" if pd.isna(first["stable_note"]) else str(first["stable_note"])
        line["Stable across panels"] = f"{first['stable']}: {note}" if note else first["stable"]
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
            "n": r["count"],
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
            line[f"Detectable: {names[ticker]}"] = f"{mine.iloc[0]:.2f}%" if len(mine) else "n/a"
        rows.append(line)
    return pd.DataFrame(rows)


def chance_note(responses: pd.DataFrame, what: str) -> str:
    """Put the number of apparent findings beside the number luck would produce."""
    parts = []
    for panel in ("primary", "secondary"):
        mine = responses[(responses["panel"] == panel) & responses["excess_low"].notna()]
        clear = int(((mine["excess_low"] > 0) | (mine["excess_high"] < 0)).sum())
        parts.append(f"{clear} of {len(mine)} in the {panel} panel")
    return (
        f"Of the {what} results with an interval, the interval excludes zero for "
        f"{' and '.join(parts)}. About 1 in 20 would do so by luck alone if no relationship "
        "existed, so isolated findings are weak evidence."
    )
