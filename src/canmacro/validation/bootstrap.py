"""Stationary block bootstrap (Politis and Romano, 1994).

Blocks of random, geometrically distributed length are drawn from the series, wrapping at its
end, so resamples keep the dependence between neighbouring months. The expected block length
follows Politis and White (2004) with the 2009 correction by Patton, Politis and White. That
rule was checked against the `arch` package's source, and against its exact value for an
autoregressive series, because the papers themselves could not be downloaded.
"""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy import stats

Floats = NDArray[np.float64]
CONFIDENCE = 0.95
MIN_FOR_INTERVAL = 5


@dataclass(frozen=True)
class Interval:
    low: float
    high: float
    standard_error: float

    def spans(self, value: float) -> bool:
        return self.low <= value <= self.high


def optimal_block_length(x: Floats) -> float:
    """Expected block length that minimises the error of the bootstrap variance of the mean."""
    n = len(x)
    centred = x - x.mean()
    variance = float(centred @ centred) / n
    if n < 11 or variance <= 1e-20:
        return 1.0
    run = max(5, int(np.log10(n)))
    longest = min(int(np.ceil(np.sqrt(n))) + run, n - 1)
    covariance = np.array([centred[k:] @ centred[: n - k] / n for k in range(longest + 1)])
    small = np.abs(covariance[1:] / variance) < 2 * np.sqrt(np.log10(n) / n)
    # The last lag that matters: every one of the next `run` autocorrelations is negligible.
    last = next(
        (k for k in range(len(small) - run + 1) if small[k : k + run].all()),
        longest,
    )
    window = min(2 * max(last, 1), longest)
    lags = np.arange(1, window + 1)
    taper = np.minimum(1.0, 2 * (1 - lags / window))
    weighted = taper * covariance[1 : window + 1]
    long_run = variance + 2 * weighted.sum()
    if long_run <= 0:
        return 1.0
    slope = 2 * (lags * weighted).sum()
    best = float((slope**2 / long_run**2 * n) ** (1 / 3))
    return float(np.clip(best, 1.0, np.ceil(min(3 * np.sqrt(n), n / 3))))


def stationary_indices(
    n: int, block_length: float, resamples: int, rng: np.random.Generator
) -> NDArray[np.int64]:
    """Row positions for each resample, shape (resamples, n)."""
    if n < 1 or block_length < 1:
        raise ValueError("need at least one row and a block length of at least 1")
    starts = rng.integers(0, n, size=(resamples, n))
    fresh = rng.random((resamples, n)) < 1 / block_length
    fresh[:, 0] = True
    position = np.arange(n)
    block_start = np.maximum.accumulate(np.where(fresh, position, 0), axis=1)
    picked: NDArray[np.int64] = np.take_along_axis(starts, block_start, axis=1)
    rows: NDArray[np.int64] = (picked + position - block_start) % n
    return rows


def resample_counts(
    n: int, block_length: float, resamples: int, rng: np.random.Generator
) -> Floats:
    """How often each row appears in each resample, shape (resamples, n)."""
    picked = stationary_indices(n, block_length, resamples, rng)
    offsets = np.arange(resamples)[:, None] * n
    counts = np.bincount((picked + offsets).ravel(), minlength=resamples * n)
    return counts.reshape(resamples, n).astype(np.float64)


def weighted_median(values: Floats, weights: Floats) -> Floats:
    """Median of `values` for each row of integer `weights`, NaN where a row is empty."""
    order = np.argsort(values)
    ranked, cumulative = values[order], weights[:, order].cumsum(axis=1)
    total = cumulative[:, -1]
    lower = (cumulative >= np.floor((total + 1) / 2)[:, None]).argmax(axis=1)
    upper = (cumulative >= np.floor(total / 2 + 1)[:, None]).argmax(axis=1)
    middle: Floats = (ranked[lower] + ranked[upper]) / 2
    return np.where(total > 0, middle, np.nan)


def interval(draws: Floats, independent: int) -> Interval | None:
    """95% percentile interval, widened for small samples, or None if there are too few.

    Plain percentile intervals are too narrow in small samples. Following Hesterberg (2015),
    the percentiles are moved out to match a t interval on `independent` observations.
    """
    if independent < MIN_FOR_INTERVAL:
        return None
    usable = draws[np.isfinite(draws)]
    t = stats.t.ppf((1 + CONFIDENCE) / 2, independent - 1)
    tail = float(stats.norm.cdf(-np.sqrt(independent / (independent - 1)) * t))
    low, high = np.quantile(usable, [tail, 1 - tail])
    return Interval(float(low), float(high), float(usable.std(ddof=1)))


def lead_over_average(
    chosen: Floats, others: Floats, periods: int, resamples: int, seed: int
) -> Interval:
    """Interval for one Sharpe ratio minus the average Sharpe ratio of the columns of `others`.

    Everything is in daily returns above the risk-free rate, and whole days are resampled.
    """
    n, middle = len(chosen), others.mean(axis=1)
    block = max(optimal_block_length(x) for x in (chosen, middle, chosen - middle))
    values = np.column_stack([chosen, others])
    rng, size, drawn = np.random.default_rng(seed), 500, []
    for start in range(0, resamples, size):
        counts = resample_counts(n, block, min(size, resamples - start), rng)
        mean = counts @ values / n
        sharpes = mean / np.sqrt((counts @ values**2 - n * mean**2) / (n - 1))
        drawn.append((sharpes[:, 0] - sharpes[:, 1:].mean(axis=1)) * np.sqrt(periods))
    found = interval(np.concatenate(drawn), n)
    if found is None:
        raise ValueError("too few days for an interval")
    return found


@dataclass(frozen=True)
class Comparison:
    """A strategy against its benchmark over the same days. Sharpe ratios are annualized."""

    sharpe: Interval
    cagr: Interval  # percent
    difference: Interval  # strategy Sharpe minus benchmark Sharpe
    observed: float  # the difference in the data
    p_value: float  # for the null that the strategy's Sharpe is no better
    block_length: float  # trading days
    resamples: int


def compare_sharpes(
    strategy: Floats,
    benchmark: Floats,
    risk_free: Floats,
    years: float,
    periods: int,
    resamples: int,
    seed: int,
) -> Comparison:
    """Resample whole days, keeping strategy and benchmark together.

    The expected block length is the longest that the autocorrelation rule asks for among the
    strategy's returns, the benchmark's returns, and the gap between them. The p-value shifts the
    resampled differences so that their centre is zero, as the null requires, and counts how often
    they reach the difference that was observed.
    """
    n = len(strategy)
    ours, theirs = strategy - risk_free, benchmark - risk_free
    if min(ours.std(), theirs.std()) <= 1e-12:
        raise ValueError("a Sharpe ratio needs returns that vary")
    block = max(optimal_block_length(x) for x in (ours, theirs, ours - theirs))
    columns = np.column_stack([ours, ours**2, theirs, theirs**2, np.log1p(strategy)])

    def sharpes(sums: Floats) -> tuple[Floats, Floats]:
        pair = []
        for k in (0, 2):
            mean = sums[:, k] / n
            variance = (sums[:, k + 1] - n * mean**2) / (n - 1)
            # A resample may hold only days in cash. It scores zero, as in the PBO test. Left
            # undefined, it would drop out of the interval and could never raise the p-value.
            flat = variance <= 1e-18
            ratio = mean / np.sqrt(np.where(flat, 1.0, variance)) * np.sqrt(periods)
            pair.append(np.where(flat, 0.0, ratio))
        return pair[0], pair[1]

    rng, size, drawn = np.random.default_rng(seed), 500, []  # in batches, to limit memory
    for start in range(0, resamples, size):
        batch = min(size, resamples - start)
        drawn.append(resample_counts(n, block, batch, rng) @ columns)
    sums = np.concatenate(drawn)
    mine, other = sharpes(sums)
    first, second = sharpes(columns.sum(axis=0)[None, :])
    observed, gaps = float(first[0] - second[0]), mine - other
    # The tolerance makes identical strategies exact ties, whatever the rounding.
    reached = int((gaps - observed >= observed - 1e-9).sum())
    found = [interval(x, n) for x in (mine, 100 * np.expm1(sums[:, 4] / years), gaps)]
    sharpe, cagr, difference = (i for i in found if i is not None)
    p_value = (1 + reached) / (1 + resamples)
    return Comparison(sharpe, cagr, difference, observed, p_value, block, resamples)
