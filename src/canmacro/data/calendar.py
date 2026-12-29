"""Alignment onto the master calendar: the benchmark ETF's own trading days."""

import logging

import pandas as pd

from canmacro.data import DataError

log = logging.getLogger(__name__)

MAX_FILL_DAYS = 3
MAX_MONTHLY_AGE_DAYS = 45


def master_calendar(benchmark: pd.Series) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(benchmark.dropna().index)


def available_from(series: pd.Series, lag_days: int, monthly: bool) -> pd.Series:
    """Re-date observations to the day they could first have been known."""
    index = pd.DatetimeIndex(series.index)
    if monthly:
        index = index + pd.offsets.MonthEnd(0)
    return series.set_axis(index + pd.Timedelta(days=lag_days))


def align_daily(
    series: pd.Series, calendar: pd.DatetimeIndex, max_fill: int = MAX_FILL_DAYS
) -> pd.Series:
    """Forward-fill onto the calendar, raising if any run of fills exceeds `max_fill`.

    Days before the first observation are dropped, never filled.
    """
    series = series.dropna()
    days = calendar[calendar >= series.index[0]]
    direct = series.reindex(days)
    filled = series.reindex(series.index.union(days)).ffill().reindex(days)
    missing = direct.isna()
    runs = missing.groupby((~missing).cumsum()).cumsum()
    if runs.max() > max_fill:
        raise DataError(
            f"{series.name}: {int(runs.max())} consecutive fills ending {runs.idxmax():%Y-%m-%d}"
        )
    for day in days[missing]:
        log.debug("%s forward-filled on %s", series.name, day.date())
    log.info("%s: %s of %s days forward-filled", series.name, int(missing.sum()), len(days))
    return filled


def align_monthly(series: pd.Series, calendar: pd.DatetimeIndex) -> pd.Series:
    """Value known at each month's last trading day. Expects an `available_from` index."""
    days = pd.Series(calendar, index=calendar)
    ends = pd.DatetimeIndex(days.groupby(calendar.to_period("M")).max())
    ends = ends[ends >= series.index[0]]
    known = pd.DatetimeIndex(series.index)
    position = known.searchsorted(ends, side="right") - 1
    age = (ends - known[position]).days
    if (age > MAX_MONTHLY_AGE_DAYS).any():
        late = ends[age > MAX_MONTHLY_AGE_DAYS][0]
        raise DataError(f"{series.name}: no release within 45 days of {late:%Y-%m-%d}")
    return pd.Series(series.to_numpy()[position], index=ends, name=series.name)
