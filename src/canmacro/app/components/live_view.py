"""Wording, figures and the chart for the live record. Everything is read from committed files."""

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from canmacro.app.components import charts, display, lab_view
from canmacro.backtest.strategy import Strategy
from canmacro.config import Config
from canmacro.live.expected import Expected
from canmacro.validation import metrics

EXPERIMENT = (
    "**This is a research experiment, not a recommendation.** It follows one fixed rule on paper. "
    "No money is invested and no order is ever placed."
)
NOT_STARTED = (
    "**The live record has not started.** It begins with the first signal that the daily GitHub "
    "Actions job commits. Nothing is filled in for earlier days, now or later."
)
WAITING = (
    "**No returns yet.** A signal is traded at the next day's close, so the first return belongs "
    "to the second trading day after the first signal."
)
PROOF = (
    "Each signal is one file in `live/signals/`, made after that day's close and committed the "
    "same evening by a GitHub Actions job. The commit shows when it was made. A commit date can be "
    "set by hand, so the independent check is the job's own run record on GitHub, whose number is "
    "in the file. Files and ledger rows are only ever added, and a test compares every committed "
    "version with the one before it."
)
SHORT_RECORD = 252


@dataclass(frozen=True)
class Record:
    """What the page shows about the live record so far."""

    days: int
    missed: int  # trading days without a signal file
    portfolio: float  # percent since the start
    benchmark: float
    tracking_error: float | None  # percent a year, against the backtest


def record(ledger: pd.DataFrame, signals: list[dict[str, Any]], config: Config) -> Record:
    # The first row carries the cost of opening the positions, which is not a tracking difference.
    gap = (ledger["portfolio_return"] - ledger["backtest_return"]).iloc[1:]
    enough = len(ledger) >= config.live.min_tracking_days
    signed = {str(s["date"]) for s in signals}
    return Record(
        len(ledger),
        int((~ledger["date"].dt.strftime("%Y-%m-%d").isin(signed)).sum()),
        float(100 * (ledger["portfolio_cumulative"].iloc[-1] - 1)),
        float(100 * (ledger["benchmark_cumulative"].iloc[-1] - 1)),
        float(100 * gap.std(ddof=1) * np.sqrt(metrics.TRADING_DAYS)) if enough else None,
    )


def position(ledger: pd.DataFrame, expected: Expected) -> str:
    """Where the live value stands against the range, without reading too much into it."""
    day, value = len(ledger), float(ledger["portfolio_cumulative"].iloc[-1])
    if day > expected.path.index[-1]:
        return (
            "The record is now longer than the saved range, so the two can no longer be compared."
        )
    low, high = (float(expected.path[c].loc[day]) for c in ("low", "high"))
    place = "inside" if low <= value <= high else "**outside**"
    text = (
        f"After {day} trading {'day' if day == 1 else 'days'}, 1 invested is worth {value:.3f}. "
        f"That is {place} the range of {low:.3f} to {high:.3f} that held 95% of the "
        "resampled backtests."
    )
    if day < SHORT_RECORD:
        text += (
            " With less than a year of history, this says very little about whether the rule works."
        )
    return text


def chart(ledger: pd.DataFrame, expected: Expected) -> go.Figure:
    """Live value against the expected range, day by day."""
    band = expected.path.iloc[: len(ledger)]
    dates = ledger["date"].iloc[: len(band)]
    edge = {"mode": "lines", "line": {"width": 0}, "hovertemplate": "%{y:.3f}"}
    figure = go.Figure(
        [
            go.Scatter(x=dates, y=band["low"], name="Low end", showlegend=False, **edge),
            go.Scatter(
                x=dates,
                y=band["high"],
                name="Expected range (95%)",
                fill="tonexty",
                fillcolor="rgba(37, 125, 224, 0.14)",
                **edge,
            ),
            *(
                charts.line(
                    pd.Index(ledger["date"]), ledger[f"{key}_cumulative"], name, colour, ".3f"
                )
                for key, name, colour in (
                    ("benchmark", "XIC buy and hold", charts.MUTED),
                    ("portfolio", "Live portfolio", charts.REGIME_COLOURS[0]),
                )
            ),
        ]
    )
    return charts.plain(figure, "Value of 1 since the start, after costs", 380)


def latest(signal: dict[str, Any], config: Config) -> str:
    """The newest signal in words."""
    names, regime = display.sector_names(config), signal["regime"]
    names |= {config.sectors.benchmark.ticker: "XIC", "cash": "cash"}
    held = ", ".join(f"{names[t]} {w:.0%}" for t, w in signal["target_weights"].items() if w)
    return (
        f"**Signal of {signal['date']}.** Regime: {regime['label']}, read at the close of "
        f"{regime['read_at']}. Target: {held}. Input hash `{signal['input_sha256'][:12]}`."
    )


def rule(signal: dict[str, Any], config: Config) -> str:
    return lab_view.describe(Strategy.model_validate(signal["strategy"]["rule"]), config)


def table(ledger: pd.DataFrame) -> pd.DataFrame:
    """The last twenty days, newest first."""
    rows = ledger.tail(20).iloc[::-1]
    return pd.DataFrame(
        {
            "Date": rows["date"].dt.strftime("%Y-%m-%d"),
            "Live return": rows["portfolio_return"].map("{:+.2%}".format),
            "XIC return": rows["benchmark_return"].map("{:+.2%}".format),
            "Live value": rows["portfolio_cumulative"].map("{:.4f}".format),
            "XIC value": rows["benchmark_cumulative"].map("{:.4f}".format),
        }
    )
