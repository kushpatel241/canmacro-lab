"""How sectors performed after each regime reading and event, with the uncertainty.

Every observation is a return earned after the regime or event was known: positions start at
that day's close. "Excess" means the sector's return minus the benchmark's over the same days.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd
from scipy import stats

from canmacro.validation import bootstrap
from canmacro.validation.bootstrap import Floats, Interval

NOT_DISTINGUISHABLE = "not distinguishable from zero in this sample"
TOO_FEW = "too few separate episodes for an interval"
NOT_COMPARABLE = "not comparable"
POWER = 0.80


@dataclass(frozen=True)
class Estimate:
    value: float
    interval: Interval | None


@dataclass(frozen=True)
class Response:
    """One sector's returns after one kind of observation."""

    count: int
    separate: int  # observations whose return windows do not overlap
    total: Estimate  # mean return, percent
    excess: Estimate  # mean excess return, percent
    median: Estimate  # median excess return
    deviation: Estimate  # standard deviation of the excess return
    low: float
    high: float
    hit_rate: Estimate  # share of observations that beat the benchmark, percent
    block_months: int

    @property
    def verdict(self) -> str:
        if self.excess.interval is None:
            return TOO_FEW
        if self.excess.interval.spans(0):
            return NOT_DISTINGUISHABLE
        return "above zero in this sample" if self.excess.value > 0 else "below zero in this sample"

    @property
    def detectable(self) -> float | None:
        """Smallest true mean excess return this sample would usually detect."""
        if self.excess.interval is None:
            return None
        freedom = self.separate - 1
        needed = stats.t.ppf((1 + bootstrap.CONFIDENCE) / 2, freedom) + stats.t.ppf(POWER, freedom)
        return float(needed * self.excess.interval.standard_error)


def separate_windows(starts: pd.DatetimeIndex, months: int) -> int:
    """How many of the return windows can be kept without any two overlapping."""
    kept, free_from = 0, pd.Timestamp.min
    for start in starts.sort_values():
        if start >= free_from:
            kept, free_from = kept + 1, start + pd.DateOffset(months=months)
    return kept


def forward_returns(prices: pd.DataFrame, starts: pd.DatetimeIndex, months: int) -> pd.DataFrame:
    """Percent return from each start's close to the last close within `months`.

    Starts whose window has not finished are dropped.
    """
    ends = starts + pd.DateOffset(months=months)
    done = ends <= prices.index[-1]
    starts, ends = starts[done], ends[done]
    position = prices.index.searchsorted(ends, side="right") - 1
    growth = prices.iloc[position].to_numpy() / prices.loc[starts].to_numpy()
    return pd.DataFrame(100 * (growth - 1), index=starts, columns=prices.columns)


def next_month_returns(prices: pd.DataFrame, month_ends: pd.DatetimeIndex) -> pd.DataFrame:
    """Percent return over the month after each month-end. The last month-end has none."""
    # Prices moved by a day end a day sooner, so the last month-end may have none yet.
    at_ends = prices.loc[month_ends[month_ends <= prices.index[-1]]]
    following: pd.DataFrame = 100 * (at_ends.shift(-1) / at_ends - 1)
    return following.iloc[:-1]


@lru_cache(maxsize=16)
def _counts(rows: int, block: int, resamples: int, seed: int) -> Floats:
    return bootstrap.resample_counts(rows, block, resamples, np.random.default_rng(seed))


def _ratio(top: Floats, bottom: Floats) -> Floats:
    return np.divide(top, bottom, out=np.full(len(bottom), np.nan), where=bottom > 0)


def block_months(monthly_excess: pd.Series, horizon: int) -> int:
    """Block length from the persistence of a sector's monthly excess returns.

    Never shorter than the return window, because overlapping windows are dependent. Tuning it
    to each regime or event instead gave erratic lengths and no better coverage in simulation.
    """
    tuned = bootstrap.optimal_block_length(monthly_excess.to_numpy(dtype=np.float64))
    return max(horizon, int(np.ceil(tuned)))


def measure(
    sector: pd.Series,
    benchmark: pd.Series,
    months: pd.PeriodIndex,
    horizon: int,
    block: int,
    resamples: int,
    seed: int,
    separate: int | None = None,
) -> Response:
    """Summarise returns indexed by start date, resampling every month in `months`.

    Months without an observation are resampled too, so the uncertainty covers how often the
    regime or event happens to occur as well as what follows it. `separate` may be given when
    the windows are known not to overlap.
    """
    starts = pd.DatetimeIndex(sector.index)
    total = sector.to_numpy(dtype=np.float64)
    excess = total - benchmark.to_numpy(dtype=np.float64)
    if not len(excess):
        raise ValueError("there are no observations to summarise")
    row = months.get_indexer(starts.to_period("M"))
    if (row < 0).any():
        raise ValueError("an observation falls outside the months being resampled")
    separate = separate_windows(starts, horizon) if separate is None else separate

    weights = _counts(len(months), block, resamples, seed)[:, row]
    drawn = weights.sum(axis=1)

    def mean_of(values: Floats) -> Floats:
        return _ratio(weights @ values, drawn)

    def estimate(value: float, draws: Floats) -> Estimate:
        return Estimate(float(value), bootstrap.interval(draws, separate))

    won = (excess > 0).astype(np.float64)
    means = mean_of(excess)
    spread = np.sqrt(np.maximum(mean_of(excess**2) - means**2, 0) * _ratio(drawn, drawn - 1))
    hit = estimate(100 * won.mean(), 100 * mean_of(won))
    return Response(
        count=len(excess),
        separate=separate,
        total=estimate(total.mean(), mean_of(total)),
        excess=estimate(excess.mean(), means),
        median=estimate(np.median(excess), bootstrap.weighted_median(excess, weights)),
        deviation=estimate(excess.std(ddof=1) if len(excess) > 1 else np.nan, spread),
        low=float(excess.min()),
        high=float(excess.max()),
        # When every outcome was the same, resampling cannot show any uncertainty.
        hit_rate=hit if 0 < won.mean() < 1 else Estimate(hit.value, None),
        block_months=block,
    )


def stability(primary: Response | None, secondary: Response | None) -> tuple[str, str]:
    """Whether the two panels agree on the mean excess return: (answer, reason)."""
    if primary is None or secondary is None:
        return NOT_COMPARABLE, "in one panel only"
    ours, theirs = primary.excess, secondary.excess
    if ours.value * theirs.value < 0:
        return "no", "unstable across sample windows: the sign differs"
    if ours.interval is None or theirs.interval is None:
        return NOT_COMPARABLE, TOO_FEW
    if not (ours.interval.spans(theirs.value) and theirs.interval.spans(ours.value)):
        return "no", "unstable across sample windows: the size differs materially"
    return "yes", ""


def distinguishable(responses: Sequence[Response]) -> tuple[int, int]:
    """How many results exclude zero, and how many had an interval at all."""
    tested = [r.excess.interval for r in responses if r.excess.interval is not None]
    return sum(not i.spans(0) for i in tested), len(tested)
