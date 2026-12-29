"""Section 4.1 anchors. Restated series use shape anchors, which revisions do not move."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

import pandas as pd

from canmacro.config import Announcements, History
from canmacro.data.splice import Seam


@dataclass(frozen=True)
class Result:
    series: str
    anchor: str
    observed: str
    passed: bool


def _peak(
    name: str, series: pd.Series, month: str, low: float, high: float, year: str | None = None
) -> Result:
    window = series.loc[year] if year else series
    when, value = window.idxmax(), float(window.max())
    scope = f"{year} maximum" if year else "All-time maximum"
    return Result(
        name,
        f"{scope} falls in {month}, between {low:g} and {high:g}",
        f"{value:.2f} in {when:%Y-%m}",
        f"{when:%Y-%m}" == month and low <= value <= high,
    )


def policy_changes(s: pd.Series) -> pd.Series:
    """Size of each change, indexed by the first day the new rate appears."""
    moves = s.diff().dropna()
    return moves[moves != 0]


def _policy_rate(s: pd.Series, announced: Announcements) -> list[Result]:
    # The data shows a change on the day it was announced or on the next business day.
    allowed = {
        pd.Timestamp(d) + k * pd.offsets.BDay() for d in announced.all_dates() for k in (0, 1)
    }
    changes = policy_changes(s)
    stray = [f"{d:%Y-%m-%d}" for d in changes.index if d not in allowed]
    floor = s.loc["2020-03-27":"2022-03-01"]
    # Scoped to the current series: the rate also stood at 5.75% in 2000.
    recent = s.loc["2009-04-21":]
    top = recent[recent == recent.max()].index[0]
    return [
        Result(
            "boc_policy_rate",
            "Changes only on announcement dates or the next business day, never daily",
            f"{len(changes)} changes since {s.index[0]:%Y-%m}, elsewhere: {stray or 'none'}",
            not stray and len(changes) > 0,
        ),
        Result(
            "boc_policy_rate",
            "0.25% on every day from 2020-03-27 through 2022-03-01",
            f"{floor.min():g} to {floor.max():g}",
            bool((floor == 0.25).all()) and len(floor) > 400,
        ),
        Result(
            "boc_policy_rate",
            "Highest since April 2009 is 5.00%, first reached in July 2023",
            f"{recent.max():g} first on {top:%Y-%m-%d}",
            float(recent.max()) == 5.0 and f"{top:%Y-%m}" == "2023-07",
        ),
    ]


def _usdcad(s: pd.Series) -> list[Result]:
    recent = s.loc[s.index[-1] - pd.DateOffset(years=10) :]
    return [
        Result(
            "usdcad",
            "Every observation in the last 10 years is above 1.0",
            f"minimum {recent.min():g} since {recent.index[0]:%Y-%m-%d}",
            bool(recent.min() > 1),
        )
    ]


def _curve(two: pd.Series, ten: pd.Series) -> list[Result]:
    gap = (two - ten).dropna()
    share = {year: float((gap.loc[year] > 0).mean()) for year in ("2023", "2024")}
    return [
        Result(
            "goc_2y vs goc_10y",
            f"2-year above 10-year on most days of {year}",
            f"{fraction:.0%} of days",
            fraction > 0.5,
        )
        for year, fraction in share.items()
    ]


def _cpi(s: pd.Series) -> list[Result]:
    recent, yoy = s.loc["2003":], s.pct_change(12) * 100
    return [
        Result(
            "cpi",
            "Index values since 2003 lie between 100 and 180",
            f"{recent.min():g} to {recent.max():g}",
            bool(recent.between(100, 180).all()),
        ),
        # Since 1992 because CPI inflation was higher in the 1970s and 1980s.
        _peak("cpi (year over year, since 1992)", yoy.loc["1992":], "2022-06", 8.0, 8.2),
    ]


def _wti(s: pd.Series) -> list[Result]:
    value = float(s.get(pd.Timestamp("2020-04-20"), float("nan")))
    return [Result("wti", "About -$37 on 2020-04-20", f"{value:g}", -38 < value < -36)]


def _monthly_since(name: str, s: pd.Series, start: str) -> Result:
    index = pd.DatetimeIndex(s.index)
    complete = index.equals(pd.date_range(start, index[-1], freq="MS"))
    span = f"{len(s)} months, {index[0]:%Y-%m} to {index[-1]:%Y-%m}"
    return Result(name, f"Monthly from {start}, no missing months", span, complete)


CHECKS: dict[tuple[str, ...], Callable[..., list[Result]]] = {
    ("usdcad",): _usdcad,
    ("goc_2y", "goc_10y"): _curve,
    ("cpi",): _cpi,
    ("unemployment_rate",): lambda s: [
        _peak("unemployment_rate", s, "2020-05", 14.1, 14.3),
    ],
    ("wti",): _wti,
    ("gz_spread",): lambda s: [
        _peak("gz_spread", s, "2008-11", 7.0, 8.5),
        _peak("gz_spread", s, "2020-03", 3.3, 4.3, "2020"),
        _monthly_since("gz_spread", s, "1973-01"),
    ],
    ("ebp",): lambda s: [
        _peak("ebp", s, "2008-10", 3.0, 3.9),
        _peak("ebp", s, "2020-03", 0.8, 1.6, "2020"),
        _monthly_since("ebp", s, "1973-01"),
    ],
}


def check_seam(name: str, history: History, seam: Seam) -> list[Result]:
    """A joined series must not jump where its two parts meet."""
    label = f"{name} (seam {history.join_date})"
    if history.kind == "same_series":
        observed = f"{seam.differing_days} of {seam.shared_days} shared days differ"
        passed = seam.differing_days == 0 and seam.shared_days >= 60
        return [Result(label, "Both sources agree on every shared day", observed, passed)]
    return [
        Result(
            label,
            "Average gap over the shared days is under 0.1%",
            f"{seam.mean_gap_pct:+.3f}% over {seam.shared_days} days "
            f"(standard deviation {seam.gap_std_pct:.2f}%)",
            abs(seam.mean_gap_pct) < 0.1 and seam.shared_days >= 60,
        ),
        Result(
            label,
            "Move across the join is within 3 standard deviations of a normal day",
            f"{seam.step_pct:+.2f}% (normal daily deviation {seam.daily_std_pct:.2f}%)",
            abs(seam.step_pct) < 3 * seam.daily_std_pct,
        ),
    ]


def check_all(series: Mapping[str, pd.Series], announced: Announcements) -> list[Result]:
    """Run every anchor. A series that could not be loaded fails its anchors."""
    results: list[Result] = []
    policy: Callable[..., list[Result]] = lambda s: _policy_rate(s, announced)  # noqa: E731
    for names, check in {("boc_policy_rate",): policy, **CHECKS}.items():
        if absent := [n for n in names if n not in series]:
            results.append(Result(" vs ".join(names), "All", f"not retrieved: {absent}", False))
        else:
            results += check(*(series[n] for n in names))
    return results
