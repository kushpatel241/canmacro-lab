"""Target weights and rebalancing dates.

A weights frame has one row per trading day and one column per fund, plus `cash`. Each row is
what the strategy wants given everything known at that day's close.
"""

from collections.abc import Sequence
from typing import Literal

import numpy as np
import pandas as pd

CASH = "cash"
TOLERANCE = 1e-8
Rule = Literal["first_trading_day_of_month", "daily", "never"]
Timing = Literal["same_close", "next_close"]
DELAY: dict[Timing, int] = {"same_close": 1, "next_close": 2}


def check_weights(weights: pd.DataFrame, max_gross: float) -> None:
    """Raise unless every row adds up to 1 with cash, and stays within the exposure limit."""
    if CASH not in weights:
        raise ValueError(f"weights need a '{CASH}' column, even if it is zero")
    if not np.isfinite(weights.to_numpy(dtype=np.float64)).all():
        raise ValueError("weights contain missing values")
    off = (weights.sum(axis=1) - 1).abs()
    if off.max() > TOLERANCE:
        raise ValueError(f"weights on {off.idxmax():%Y-%m-%d} do not add up to 1 with cash")
    gross = weights.drop(columns=CASH).abs().sum(axis=1)
    if gross.max() > max_gross + TOLERANCE:
        raise ValueError(
            f"gross exposure of {gross.max():.2f} on {gross.idxmax():%Y-%m-%d} is above the "
            f"limit of {max_gross:.2f}. The weights are refused, not scaled down."
        )


def rebalance_days(days: pd.DatetimeIndex, rule: Rule) -> pd.DatetimeIndex:
    """Days on which the portfolio trades. The first day always does, to open the positions."""
    if rule == "daily":
        return days
    if rule == "never":
        return days[:1]
    months = days.to_period("M")
    first = np.append(True, months[1:] != months[:-1])
    opening: pd.DatetimeIndex = days[np.flatnonzero(first)]
    return opening


def constant(days: pd.DatetimeIndex, weights: dict[str, float]) -> pd.DataFrame:
    """The same target every day, with whatever is left over held in cash."""
    row = {**weights, CASH: 1 - sum(weights.values())}
    return pd.DataFrame(row, index=days)


def equal_weight(days: pd.DatetimeIndex, tickers: Sequence[str]) -> pd.DataFrame:
    return constant(days, dict.fromkeys(tickers, 1 / len(tickers)))
