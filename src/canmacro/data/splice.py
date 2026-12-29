"""Join an older series onto a current one, and measure the seam between them."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from canmacro.config import History
from canmacro.data import DataError


@dataclass(frozen=True)
class Seam:
    """How the two series compare over the days on which both exist."""

    shared_days: int
    differing_days: int
    mean_gap_pct: float
    gap_std_pct: float
    step_pct: float  # move across the join, older series to newer
    daily_std_pct: float  # typical daily move of the older series in the year before


def clean(older: pd.Series, zero_means_missing: bool) -> pd.Series:
    """Drop placeholder zeros, which may only fall on weekends."""
    if not zero_means_missing:
        return older
    zeros = pd.DatetimeIndex(older.index[older == 0])
    if (zeros.day_of_week < 5).any():
        raise DataError(f"{older.name}: a zero falls on a weekday, so it is not a weekend marker")
    return older[older != 0]


def join(older: pd.Series, newer: pd.Series, history: History) -> pd.Series:
    """Older values before the join date, newer values from it. Nothing is rescaled."""
    at = pd.Timestamp(history.join_date)
    if newer.index[0] > at or older.index[-1] < at:
        raise DataError(f"The two series do not overlap at the join date {history.join_date}")
    before = older.loc[pd.Timestamp(history.start) :]
    joined: pd.Series = pd.concat([before[before.index < at], newer.loc[at:]])
    joined.name = newer.name
    return joined


def seam(older: pd.Series, newer: pd.Series, history: History) -> Seam:
    at = pd.Timestamp(history.join_date)
    shared = older.index.intersection(newer.index)
    gap = 100 * np.log(newer[shared] / older[shared])
    before = older[older.index < at]
    moves = 100 * np.log(before).diff().loc[at - pd.DateOffset(years=1) :]
    return Seam(
        shared_days=len(shared),
        differing_days=int((~np.isclose(newer[shared], older[shared])).sum()),
        mean_gap_pct=float(gap.mean()),
        gap_std_pct=float(gap.std()),
        step_pct=float(100 * np.log(newer.loc[at:].iloc[0] / before.iloc[-1])),
        daily_std_pct=float(moves.std()),
    )
