"""Growth/inflation regime classification from data known at each month-end."""

from collections.abc import Mapping

import numpy as np
import pandas as pd
from pandas.tseries.holiday import GoodFriday

from canmacro.config import Component, RegimeConfig, SeriesSpec
from canmacro.data import DataError, calendar

MONTHS_PER_YEAR = 12


def extended_calendar(days: pd.DatetimeIndex, first: pd.Timestamp) -> pd.DatetimeIndex:
    """The master calendar, preceded by ordinary weekdays before the benchmark existed.

    Only month-ends are read from the earlier part, to give the z-scores their history.
    """
    earlier = pd.bdate_range(first, days[0] - pd.Timedelta(days=1))
    return pd.DatetimeIndex(earlier.append(days))


def complete_month_ends(days: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Last trading day of each month, without a final month that is still running.

    TSX closes on Good Friday, which is sometimes the last weekday of a month, as in 2018 and 2024.
    The month is then over a day early, and a live signal has to know that.
    """
    ends = pd.DatetimeIndex(pd.Series(days, index=days).groupby(days.to_period("M")).max())
    left = pd.bdate_range(days[-1], days[-1] + pd.offsets.MonthEnd(0))[1:]
    finished = left.isin(GoodFriday.dates(days[-1], days[-1] + pd.offsets.MonthEnd(1))).all()
    return ends if finished else ends[:-1]


def year_over_year(index: pd.Series) -> pd.Series:
    return 100 * (index / index.shift(MONTHS_PER_YEAR) - 1)


def _require_monthly(series: pd.Series) -> pd.Series:
    months = pd.DatetimeIndex(series.index).to_period("M")
    if len(months) != (months[-1] - months[0]).n + 1 or not months.is_unique:
        raise DataError(f"{series.name}: a month is missing, so changes cannot be computed")
    return series


def _transform(values: pd.Series, component: Component) -> pd.Series:
    months = component.months or 0
    match component.transform:
        case "level":
            return values
        case "change":
            return values.diff(months)
        case "yoy":
            return year_over_year(values)
        case "yoy_change":
            return year_over_year(values).diff(months)
        case _:
            raise ValueError(f"{component.name}: {component.transform} needs two daily series")


def component_values(
    component: Component,
    macro: Mapping[str, pd.Series],
    specs: Mapping[str, SeriesSpec],
    days: pd.DatetimeIndex,
) -> pd.Series:
    """The component at each month-end, using only what had been published by then."""
    ends = complete_month_ends(days)

    def known(name: str, series: pd.Series) -> pd.Series:
        spec = specs[name]
        dated = calendar.available_from(
            series, spec.publication_lag_days, spec.frequency == "monthly"
        )
        return dated.loc[days[0] - pd.Timedelta(days=45) :]

    first = component.inputs[0]
    if specs[first].frequency == "monthly":
        # Transform first: a change compares reference months, not the dates of release.
        changed = _transform(_require_monthly(macro[first]), component).dropna()
        return calendar.align_monthly(known(first, changed), days).reindex(ends)
    at_ends = [
        calendar.align_daily(known(n, macro[n]), days).reindex(ends) for n in component.inputs
    ]
    if component.transform == "difference":
        return at_ends[0] - at_ends[1]
    return _transform(at_ends[0], component)


def expanding_zscore(values: pd.Series, min_months: int) -> pd.Series:
    """Compare each value with the mean and deviation of the history up to that month."""
    history = values.expanding(min_periods=min_months)
    return (values - history.mean()) / history.std()


def apply_dwell(regime: pd.Series, months: int) -> pd.Series:
    """Switch only after a new regime has held for `months` in a row. 1 changes nothing."""
    settled: list[object] = []
    streak = 0
    for i, now in enumerate(regime):
        streak = streak + 1 if i and now == regime.iloc[i - 1] else 1
        settled.append(now if not settled or streak >= months else settled[-1])
    return pd.Series(settled, index=regime.index, name=regime.name)


def classify(
    config: RegimeConfig,
    macro: Mapping[str, pd.Series],
    specs: Mapping[str, SeriesSpec],
    days: pd.DatetimeIndex,
) -> pd.DataFrame:
    """Growth and inflation scores, regime id and inversion flag at each month-end."""
    # Eight months of run-up, because the oil input compares with six months earlier.
    days = extended_calendar(days, pd.Timestamp(config.zscore_start) - pd.DateOffset(months=8))
    scores = {}
    for name, components in (
        ("growth", config.composites.growth),
        ("inflation", config.composites.inflation),
    ):
        parts = [
            c.sign
            * expanding_zscore(
                component_values(c, macro, specs, days).loc[pd.Timestamp(config.zscore_start) :],
                config.zscore_min_months,
            )
            for c in components
        ]
        scores[name] = pd.concat(parts, axis=1).mean(axis=1, skipna=False)
    result = pd.DataFrame(scores).dropna()
    ids = {(r.growth, r.inflation): r.id for r in config.regimes}
    signs = np.where(result > 0, 1, -1)
    regime = pd.Series([ids[g, i] for g, i in signs.tolist()], index=result.index, name="regime")
    result["regime"] = apply_dwell(regime, config.min_dwell_months)
    flag = config.flags.curve_inverted
    gap = component_values(
        Component(
            name="gap",
            inputs=[flag.greater, flag.lesser],
            transform="difference",
            months=None,
            sign=1,
        ),
        macro,
        specs,
        days,
    )
    result["curve_inverted"] = gap.reindex(result.index) > 0
    return result


def transitions_per_year(regime: pd.Series) -> float:
    changes = int((regime != regime.shift()).sum()) - 1
    return changes / (len(regime) - 1) * MONTHS_PER_YEAR
