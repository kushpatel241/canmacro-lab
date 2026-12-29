"""Two predictions that can fail sooner than the one about value (PREREGISTRATION.md, section 11).

The signal path is the share of days on which the rule holds its sectors instead of the benchmark.
The tracking error is how far its daily returns stray from the benchmark's.
"""

from collections.abc import Sequence
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from canmacro.validation import bootstrap
from canmacro.validation.metrics import TRADING_DAYS

Floats = NDArray[np.float64]
SHARES = [0.025, 0.5, 0.975]
ENOUGH, TARGET = 0.90, 0.95  # of past stretches inside: accepted as it is, and after widening


@dataclass(frozen=True)
class Range:
    days: int
    low: float
    middle: float
    high: float
    inside: float  # percent of past stretches of this length inside, before any widening
    stretches: int  # how many there are. They overlap, so far fewer are independent
    widened: float  # 0 if it was not: points for a share, a ratio for a tracking error


def check(days: int, drawn: Floats, past: Floats, in_ratio: bool) -> Range:
    """The middle 95% of `drawn`, widened if fewer than 90% of past stretches fall inside."""
    low, middle, high = (float(v) for v in np.quantile(drawn, SHARES))
    inside = float(((past >= low) & (past <= high)).mean())
    widened = 0.0
    if inside < ENOUGH:
        if in_ratio:
            outside = np.maximum(low / past, past / high)
            widened = float(np.quantile(outside, TARGET, method="higher"))
            low, high = low / widened, high * widened
        else:
            outside = np.maximum(low - past, past - high)
            widened = float(np.quantile(outside, TARGET, method="higher"))
            low, high = max(low - widened, 0.0), min(high + widened, 100.0)
    return Range(days, low, middle, high, 100 * inside, len(past), widened)


def share_on(on: NDArray[np.bool_], lengths: NDArray[np.int64], days: int) -> Floats:
    """Percent of the first `days` days that are on. Rows are paths, columns are months."""
    ends = np.minimum(np.cumsum(lengths, axis=1), days)
    if (ends[:, -1] < days).any():
        raise ValueError("a path is shorter than the horizon")
    used = np.diff(ends, axis=1, prepend=0)
    found: Floats = 100 * (used * on).sum(axis=1) / days
    return found


def signal_path(
    regimes: pd.Series,
    lengths: pd.Series,
    wanted: str,
    horizons: Sequence[int],
    resamples: int,
    seed: int,
    enough: int = 0,
) -> tuple[list[Range], float, list[float]]:
    """Intervals for the share of days on, for a record that starts from the latest regime.

    `regimes` has one label per month-end, and `lengths` the trading days of the month after it, in
    which that label is acted on. Also returns the block length and, for each horizon, the percent
    of paths with at least `enough` days on.
    """
    labels, days = regimes.to_numpy(), lengths.to_numpy(dtype=np.int64)
    on, n = labels == wanted, len(labels)
    block = bootstrap.optimal_block_length(on.astype(np.float64))
    months = int(np.ceil(max(horizons) / days.min())) + 1
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n, size=(resamples, months))
    # The first month acted on is the one after a past month with the regime that holds now.
    starts[:, 0] = rng.choice(np.flatnonzero(labels[:-1] == labels[-1]) + 1, size=resamples)
    fresh = rng.random((resamples, months)) < 1 / block
    fresh[:, 0] = True
    position = np.arange(months)
    begun = np.maximum.accumulate(np.where(fresh, position, 0), axis=1)
    rows = (np.take_along_axis(starts, begun, axis=1) + position - begun) % n

    found, reached = [], []
    for horizon in horizons:
        drawn = share_on(on[rows], days[rows], horizon)
        past = [
            share_on(on[None, first:], days[None, first:], horizon)[0]
            for first in range(n)
            if days[first:].sum() >= horizon
        ]
        found.append(check(horizon, drawn, np.array(past), in_ratio=False))
        reached.append(float(100 * (drawn * horizon / 100 >= enough - 1e-6).mean()))
    return found, block, reached


def yearly(gaps: Floats) -> Floats:
    """Annualized root mean square, in percent, along the last axis."""
    found: Floats = 100 * np.sqrt(TRADING_DAYS * (gaps**2).mean(axis=-1))
    return found


def tracking_error(
    gaps: pd.Series, horizons: Sequence[int], resamples: int, seed: int
) -> tuple[list[Range], float]:
    """Intervals for the tracking error on days away from the benchmark, and the block length."""
    away = gaps.to_numpy(dtype=np.float64)
    if len(away) < max(horizons):
        raise ValueError("the backtest has fewer days away than the horizon")
    block = max(bootstrap.optimal_block_length(x) for x in (away, away**2))
    rng, size = np.random.default_rng(seed), 500  # in batches, to limit memory
    drawn: dict[int, list[Floats]] = {h: [] for h in horizons}
    for start in range(0, resamples, size):
        batch = min(size, resamples - start)
        rows = bootstrap.stationary_indices(len(away), block, batch, rng)
        for horizon in horizons:
            drawn[horizon].append(yearly(away[rows[:, :horizon]]))
    found = []
    for horizon in horizons:
        past = yearly(np.lib.stride_tricks.sliding_window_view(away, horizon))
        found.append(check(horizon, np.concatenate(drawn[horizon]), past, in_ratio=True))
    return found, block


def resolves(ranges: Sequence[Range], widest: float) -> int:
    """The first horizon whose interval is narrow enough to rule something out, or the last one."""
    return next((r.days for r in ranges if r.high - r.low <= widest), ranges[-1].days)


def table(ranges: Sequence[Range]) -> list[dict[str, float]]:
    return [{k: round(v, 4) for k, v in asdict(r).items()} for r in ranges]
