"""Macro event detection. Each episode is dated to the first trading day it was known."""

from collections.abc import Mapping

import pandas as pd

from canmacro.config import Event, EventConfig, EventRule, SeriesSpec
from canmacro.data import calendar
from canmacro.features.regimes import year_over_year


def _condition(rule: EventRule, values: pd.Series) -> pd.Series:
    limit = rule.threshold or 0.0
    match rule.kind:
        case "crosses_above":
            return values > limit
        case "crosses_below":
            return values < limit
        case "pct_change_above" | "pct_change_below":
            base = values.shift(rule.window or 0)
            # Oil closed below zero in April 2020. A percentage of that has no meaning.
            change = 100 * (values / base - 1).where(base > 0)
            return change > limit if rule.kind == "pct_change_above" else change < limit
        case "std_change_above":
            change = values.diff(rule.window or 0)
            basis = change if rule.std_of == "change" else values
            usual = basis.expanding(min_periods=rule.min_history or 2).std().shift(1)
            return change > limit * usual
        case _:
            raise ValueError(f"{rule.kind} is not a condition")


def episode_starts(condition: pd.Series, rearm: int) -> pd.DatetimeIndex:
    """Dates on which the condition turns true after at least `rearm` rows of being false."""
    off = (~condition).astype(int)
    quiet = off.rolling(rearm).sum().shift(1) == rearm
    return pd.DatetimeIndex(condition.index[condition & quiet])


def _daily(
    name: str,
    macro: Mapping[str, pd.Series],
    specs: Mapping[str, SeriesSpec],
    days: pd.DatetimeIndex,
) -> pd.Series:
    if name == "canada_term_spread":
        return _daily("goc_10y", macro, specs, days) - _daily("goc_2y", macro, specs, days)
    known = calendar.available_from(macro[name], specs[name].publication_lag_days, False)
    return calendar.align_daily(known.loc[days[0] :], days)


def detect(
    event: Event,
    config: EventConfig,
    macro: Mapping[str, pd.Series],
    specs: Mapping[str, SeriesSpec],
    days: pd.DatetimeIndex,
) -> pd.DatetimeIndex:
    """Every episode of one event since the start of the master calendar."""
    rule = event.rule
    source = "cpi" if rule.series == "cpi_yoy" else rule.series
    if source in specs and specs[source].frequency == "monthly":
        values = macro[source]
        if rule.series == "cpi_yoy":
            values = year_over_year(values)
        condition = calendar.available_from(
            _condition(rule, values.dropna()), specs[source].publication_lag_days, True
        )
        released = episode_starts(condition, 1)
        released = released[(released >= days[0]) & (released <= days[-1])]
        return pd.DatetimeIndex(days[days.searchsorted(released)])
    values = _daily(rule.series, macro, specs, days)
    if rule.kind.startswith("step_"):
        moves = values.diff()
        return pd.DatetimeIndex(days[(moves > 0) if rule.kind == "step_up" else (moves < 0)])
    return episode_starts(_condition(rule, values), config.rearm_trading_days)
