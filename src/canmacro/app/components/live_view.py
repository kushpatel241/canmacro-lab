"""Wording, figures and the chart for the live record. Everything is read from committed files."""

import json
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from canmacro.app.components import charts, display, lab_view
from canmacro.backtest.strategy import Strategy
from canmacro.config import Config
from canmacro.live import sharper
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


PLAIN = (
    "**This record does not exist to show that the rule works.** It exists to show whether a "
    "prediction made in advance holds up. The rule was fixed first, its backtest was published "
    "next, and the record starts after both. If the rule ever changes, a new record starts.\n\n"
    "**The choice of rule was not fully blind.** Its backtest had not been run, but the results of "
    "both sectors in this regime had already been published by this project."
)
CHANCE = (
    "**Three predictions, more chances to fail.** Each is judged on its own at 95%. Even if all "
    "three methods are right, there is about a 14% chance that at least one fails."
)
DAYS_A_YEAR = 251  # trading days in Toronto, for turning a day count into a rough date


def _panel(test: pd.Series) -> str:
    """One panel's result in a sentence."""
    low, high = test["difference_low"], test["difference_high"]
    clear = "" if low > 0 or high < 0 else ", not distinguishable from zero in this sample"
    return (
        f"- **{str(test['panel']).capitalize()} panel, {test['opened']} to {test['last']}:** "
        f"{test['verdict']}. In the later months its Sharpe ratio after costs was "
        f"{test['out_of_sample_net']:.2f}, against {test['benchmark_out_of_sample']:.2f} for XIC. "
        f"The difference is {test['difference']:+.2f} (95% interval {low:+.2f} to {high:+.2f}"
        f"{clear}). p = {test['p_value']:.2f}, PBO = {test['pbo']:.2f}, DSR vs benchmark = "
        f"{test['benchmark_probability']:.2f}."
    )


def found(expected: Expected) -> str:
    """What the backtest found, on both panels."""
    lines = "\n".join(_panel(row) for _, row in expected.tests.iterrows())
    size = float(str(expected.meta["yearly_gap"]))
    return (
        f"**What the backtest found**\n\n{lines}\n\nOver the whole {expected.meta['panel']} panel "
        f"the rule earned {abs(size):.1f}% a year {'more' if size > 0 else 'less'} than XIC, after "
        "costs."
    )


def cost_and_trials(expected: Expected, config: Config) -> str:
    """Cost assumptions and trial count, shown beside the locked backtest text above -- never
    inside it, since `found()`'s wording is byte-identical to the already-published
    `data/live_backtest.md` and must stay that way.
    """
    bps, borrow = config.costs.transaction_cost_bps, config.costs.borrow_cost_annual * 100
    counts = ", ".join(
        f"{row['panel']} N = {row['benchmark_trials']}" for _, row in expected.tests.iterrows()
    )
    return (
        f"Costs assumed: {bps:.0f}bp one-way, {borrow:.1f}%/year to borrow. Trial count for the "
        f"Deflated Sharpe above: {counts}."
    )


def prediction(expected: Expected, config: Config) -> str:
    """The prediction. Which of the three applies was settled before the backtest was run."""
    meta, last = expected.meta, config.live.checkpoints[-1]
    low, high = (float(expected.path[f"relative_{c}"].loc[last]) for c in ("low", "high"))
    band = (
        f"After {last} trading days, the live portfolio should be worth between {low:.2f} and "
        f"{high:.2f} times as much as XIC"
    )
    match meta["prediction"]:
        case "edge":
            said = f"The rule will beat XIC. {band}, as in 95% of resampled backtests."
        case "shortfall":
            said = f"The rule will trail XIC. {band}, as in 95% of resampled backtests."
        case _:
            said = (
                "The live record will track XIC within noise, because the backtest shows no edge "
                f"that can be told apart from zero. {band}. That is the 95% range for chance alone."
            )
    return f"**What we therefore expect**\n\n{said}"


def strength(expected: Expected, config: Config) -> str:
    """How much a met prediction would prove. Without this the prediction would sound bolder."""
    meta, live = expected.meta, config.live
    years = live.checkpoints[-1] / metrics.TRADING_DAYS
    kind = "null result" if meta["prediction"] == "within noise" else "prediction"
    text = (
        f"**What it means if it holds**\n\nA {kind} published in advance will have come "
        "true on data that did not exist yet. That is worth more than a good backtest, because "
        "nobody could fit it to the answer.\n\n"
        "**How strong the test is**\n\nThe range is wide, so it is easy to stay inside. Over "
        f"{years:.0f} years, only a true lead or shortfall of about "
        f"{float(str(meta['detectable_gap'])):.0f}% a year would be likely to break it (80% of the "
        "time). A smaller edge could exist and go unnoticed."
    )
    if meta["years_to_detect"] is not None:
        text += (
            " An edge as large as the backtest's would take about "
            f"{float(str(meta['years_to_detect'])):,.0f} years to detect."
        )
    marks = ", ".join(str(d) for d in live.checkpoints[:-1])
    return text + (
        f"\n\nThe prediction is judged after {marks} and {live.checkpoints[-1]} trading days, and "
        "the last one decides. Outside its regime the rule holds XIC, so it cannot differ from it. "
        f"In the backtest it held something else on {float(str(meta['active_share'])):.0f}% of "
        f"days. If the live record has done so on fewer than {live.min_active_days} days, the "
        "answer is "
        "*not tested*, not *held up*."
    )


def about(day: int, first: pd.Timestamp) -> str:
    """Roughly when a record that starts on `first` reaches this many trading days."""
    return f"about {first + pd.Timedelta(days=365.25 * day / DAYS_A_YEAR):%B %Y}"


def _start(expected: Expected) -> pd.Timestamp:
    """The first return comes two trading days after the first signal."""
    return pd.Timestamp(str(expected.sharper["fixed_on"])) + pd.Timedelta(days=5)


def signal_path(expected: Expected, config: Config) -> str:
    path, limits = expected.sharper["signal_path"], config.live.sharper
    ranges = {int(r["days"]): r for r in path["ranges"]}
    day, soonest = int(path["judged_on_day"]), min(ranges)
    chosen, early = ranges[day], ranges[soonest]
    narrow = chosen["high"] - chosen["low"] <= limits.widest_path
    limit = (
        ""
        if narrow
        else f" Even after {day} days the interval is wider than the {limits.widest_path:.0f} "
        "points wanted, so **this prediction can hardly fail**. It would catch a regime that is "
        "stuck on or off, and little else."
    )
    return (
        "**What we expect:** the rule will hold energy and materials instead of XIC on "
        f"**{chosen['low']:.0f}% to {chosen['high']:.0f}%** of the first {day} trading days. The "
        f"middle estimate is {chosen['middle']:.0f}%, and in the past it was "
        f"{path['past_share']:.0f}% of months.\n\n"
        f"**When it is judged:** once, after {day} trading days, {about(day, _start(expected))} if "
        "the record starts now. It uses no returns, only the regime readings.\n\n"
        "**How strong the test is:** regimes last for months, so a short record says little. "
        f"After {soonest} days, anything from {early['low']:.0f}% to {early['high']:.0f}% would be "
        f"ordinary.{limit}\n\n"
        f"**When it is not a test:** if more than {100 - limits.min_signed_share:.0f}% of the days "
        "have no signal file."
    )


def tracking_error(expected: Expected, config: Config) -> str:
    error, live = expected.sharper["tracking_error"], config.live
    longest, least = error["ranges"][-1], live.min_active_days
    share = float(expected.sharper["signal_path"]["past_share"]) / 100
    low, high = (longest[c] * np.sqrt(share) for c in ("low", "high"))
    chances = expected.sharper["signal_path"]["chance_of_enough_days"]
    odds = ", ".join(f"{float(chances[str(d)]):.0f}% by day {d}" for d in live.checkpoints)
    first = live.checkpoints[0]
    return (
        "**What we expect:** on days away from XIC, the tracking error will be "
        f"**{longest['low']:.0f}% to {longest['high']:.0f}% a year** once there are "
        f"{longest['days']} such days. With fewer days the interval is wider, as the table shows. "
        "On days in XIC it is zero. So the figure for the whole portfolio is this one times the "
        "square root of the share of days away. At the past share, that is "
        f"{low:.0f}% to {high:.0f}% a year. The backtest had {error['backtest_all_days']:.1f}%.\n\n"
        f"**When it is judged:** once, after {first} trading days "
        f"({about(first, _start(expected))} if the record starts now), if the rule has then been "
        f"away from XIC on at least {least} days. If not, at the next of "
        f"{', '.join(str(d) for d in live.checkpoints[1:])} days.\n\n"
        "**When it is not a test:** if that never happens. The estimated chance of enough days "
        f"away is {odds}.\n\n"
        "**How strong the test is:** this one can fail. It would do so if energy and materials "
        "moved much more, or much less, differently from the market than in the past."
    )


def path_ranges(expected: Expected) -> pd.DataFrame:
    path = expected.sharper["signal_path"]
    return pd.DataFrame(
        {
            "After trading days": str(r["days"]) + (" ← judged" if r["days"] == day else ""),
            "Days away from XIC, 95% interval": f"{r['low']:.0f}% to {r['high']:.0f}%",
            "Middle": f"{r['middle']:.0f}%",
            "Past stretches inside, before widening": f"{r['inside']:.0f}%",
        }
        for r in path["ranges"]
        for day in [path["judged_on_day"]]
    )


def error_ranges(expected: Expected) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Days away from XIC": f"{r['days']} or more",
            "Tracking error on those days, 95% interval": f"{r['low']:.1f}% to {r['high']:.1f}%",
            "Middle": f"{r['middle']:.1f}%",
            "Past stretches inside, before widening": f"{r['inside']:.0f}%",
        }
        for r in expected.sharper["tracking_error"]["ranges"]
    )


@dataclass(frozen=True)
class Record:
    """What the page shows about the live record so far."""

    days: int
    missed: int  # trading days without a signal file
    portfolio: float  # percent since the start
    benchmark: float
    tracking_error: float | None  # percent a year, against the backtest
    active: int  # days on which it held something other than XIC


def _away(ledger: pd.DataFrame, config: Config) -> pd.Series:
    """Whether the portfolio held something other than XIC, day by day."""
    benchmark = config.sectors.benchmark.ticker
    held: pd.Series = ledger["target_weights"].map(lambda text: set(json.loads(text)))
    return held != {benchmark}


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
        int(_away(ledger, config).sum()),
    )


def ratio(ledger: pd.DataFrame) -> pd.Series:
    found: pd.Series = ledger["portfolio_cumulative"] / ledger["benchmark_cumulative"]
    return found


def judged(ledger: pd.DataFrame, expected: Expected, config: Config) -> pd.DataFrame:
    """The answer at each checkpoint, by the rules of PREREGISTRATION.md, section 10."""
    values, away = ratio(ledger), _away(ledger, config).cumsum()
    rows = []
    for day in config.live.checkpoints:
        low, high = (float(expected.path[f"relative_{c}"].loc[day]) for c in ("low", "high"))
        row = {"Trading day": str(day), "Predicted range": f"{low:.2f} to {high:.2f}"}
        if len(ledger) < day:
            answer, value, active = (
                _countdown(ledger, day),
                "",
                "",
            )
        else:
            reached, count = float(values.iloc[day - 1]), int(away.iloc[day - 1])
            value, active = f"{reached:.3f}", str(count)
            if count < config.live.min_active_days:
                answer = "not tested"
            else:
                answer = _inside(reached, low, high)
        rows.append(row | {"Live ÷ XIC": value, "Days away from XIC": active, "Answer": answer})
    return pd.DataFrame(rows)


def _countdown(ledger: pd.DataFrame, day: int) -> str:
    left = day - len(ledger)
    return f"in {left} trading day{'s' if left > 1 else ''}"


def _inside(value: float, low: float, high: float) -> str:
    return "held up" if low <= value <= high else "did not hold up"


def path_answer(
    ledger: pd.DataFrame, signals: list[dict[str, Any]], expected: Expected, config: Config
) -> dict[str, str]:
    """Prediction 2, by the rules of PREREGISTRATION.md, section 11."""
    path = expected.sharper["signal_path"]
    day = int(path["judged_on_day"])
    chosen = next(r for r in path["ranges"] if r["days"] == day)
    seen = ledger.iloc[:day]
    share = float(100 * _away(seen, config).mean())
    signed = seen["date"].dt.strftime("%Y-%m-%d").isin({str(s["date"]) for s in signals})
    if len(ledger) < day:
        answer = _countdown(ledger, day)
    elif 100 * signed.mean() < config.live.sharper.min_signed_share:
        answer = "not tested"
    else:
        answer = _inside(share, chosen["low"], chosen["high"])
    return {
        "Prediction": "2. Signal path",
        "Predicted": f"{chosen['low']:.0f}% to {chosen['high']:.0f}% of days",
        "Live so far": f"{share:.0f}% of days",
        "Answer": answer,
    }


def error_answer(ledger: pd.DataFrame, expected: Expected, config: Config) -> dict[str, str]:
    """Prediction 3, by the rules of PREREGISTRATION.md, section 11."""
    live, away = config.live, _away(ledger, config)
    counts = away.cumsum()
    day = next(
        (
            d
            for d in live.checkpoints
            if len(ledger) < d or int(counts.iloc[d - 1]) >= live.min_active_days
        ),
        None,
    )
    seen = ledger.iloc[:day]
    gaps = (seen["portfolio_return"] - seen["benchmark_return"]).to_numpy(dtype=np.float64)
    value, days = float(sharper.yearly(gaps)), int(away.iloc[:day].sum())
    fits = [r for r in expected.sharper["tracking_error"]["ranges"] if r["days"] <= days]
    scale = float(np.sqrt(days / len(seen)))
    predicted = f"needs {live.min_active_days} days away from XIC"
    if fits:
        predicted = f"{fits[-1]['low'] * scale:.1f}% to {fits[-1]['high'] * scale:.1f}% a year"
    if day is None or (len(ledger) >= day and not fits):
        answer = "not tested"
    elif len(ledger) < day:
        answer = _countdown(ledger, day)
    else:
        answer = _inside(value, fits[-1]["low"] * scale, fits[-1]["high"] * scale)
    return {
        "Prediction": "3. Tracking error",
        "Predicted": predicted,
        "Live so far": f"{value:.1f}% a year",
        "Answer": answer,
    }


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


def _band(ledger: pd.DataFrame, expected: Expected, prefix: str, name: str) -> list[go.Scatter]:
    band = expected.path.iloc[: len(ledger)]
    dates = ledger["date"].iloc[: len(band)]
    edge = {"mode": "lines", "line": {"width": 0}, "hovertemplate": "%{y:.3f}"}
    fill = {"fill": "tonexty", "fillcolor": "rgba(37, 125, 224, 0.14)"}
    return [
        go.Scatter(x=dates, y=band[f"{prefix}low"], name="Low end", showlegend=False, **edge),
        go.Scatter(x=dates, y=band[f"{prefix}high"], name=name, **fill, **edge),
    ]


def against_xic(ledger: pd.DataFrame, expected: Expected) -> go.Figure:
    """The figure the prediction is about: live value divided by XIC's."""
    dates, blue = pd.Index(ledger["date"]), charts.REGIME_COLOURS[0]
    figure = go.Figure(
        [
            *_band(ledger, expected, "relative_", "Predicted range (95%)"),
            charts.line(dates, ratio(ledger), "Live ÷ XIC", blue, ".3f"),
        ]
    )
    figure.add_hline(y=1, line={"width": 1, "color": charts.MUTED})
    return charts.plain(figure, "Live portfolio's value divided by XIC's, after costs", 340)


def chart(ledger: pd.DataFrame, expected: Expected) -> go.Figure:
    """Both values against the range the backtest gives for the portfolio itself."""
    dates = pd.Index(ledger["date"])
    figure = go.Figure(
        [
            *_band(ledger, expected, "", "Range from the backtest (95%)"),
            *(
                charts.line(dates, ledger[f"{key}_cumulative"], name, colour, ".3f")
                for key, name, colour in (
                    ("benchmark", "XIC buy and hold", charts.MUTED),
                    ("portfolio", "Live portfolio", charts.REGIME_COLOURS[0]),
                )
            ),
        ]
    )
    return charts.plain(figure, "Value of 1 since the start, after costs", 340)


def latest(signal: dict[str, Any], config: Config) -> str:
    """The newest signal in words."""
    names, regime = display.sector_names(config), signal["regime"]
    names |= {config.sectors.benchmark.ticker: "XIC", "cash": "cash"}
    held = ", ".join(f"{names[t]} {w:.0%}" for t, w in signal["target_weights"].items() if w)
    return (
        f"**Signal of {signal['date']}.** Regime: {regime['label']}, read at the close of "
        f"{regime['read_at']}. Target: {held}. Input hash `{signal['input_sha256'][:12]}`."
    )


def rule(strategy: Strategy, config: Config) -> str:
    return lab_view.describe(strategy, config)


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
