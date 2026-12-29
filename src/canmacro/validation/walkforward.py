"""Expanding-window walk-forward validation.

At each decision date the variant with the best net Sharpe ratio so far is chosen, using only
returns up to that day's close. Its weights are then held for the next test window. The chosen
stretches are joined and run through the backtest engine as one portfolio, so switching between
variants pays its own trading costs.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

import pandas as pd

from canmacro.backtest.engine import Backtest, Book
from canmacro.validation import metrics

Simulate = Callable[[pd.DataFrame], Backtest]


@dataclass(frozen=True)
class Fold:
    decided: pd.Timestamp  # training ends at this close
    ends: pd.Timestamp
    chosen: str


@dataclass(frozen=True)
class WalkForward:
    folds: list[Fold]
    variants: dict[str, Backtest]  # every variant over the whole period
    chosen: Backtest  # out of sample only


def decisions(days: pd.DatetimeIndex, train_months: int, test_months: int) -> list[pd.Timestamp]:
    """Last trading day of each training window. The month in which `days` starts is extra."""
    months = days.to_period("M")
    found = []
    month = months[0] + train_months
    while month < months[-1]:
        found.append(pd.Timestamp(days[months == month][-1]))
        month += test_months
    if not found:
        raise ValueError(f"walk-forward needs more than {train_months} months of data")
    return found


def excess(book: Book, risk_free: pd.Series) -> pd.Series:
    result: pd.Series = book.returns - risk_free.loc[book.returns.index]
    return result


def run(
    weights: Mapping[str, pd.DataFrame],
    simulate: Simulate,
    risk_free: pd.Series,
    train_months: int,
    test_months: int,
) -> WalkForward:
    """`weights` holds every variant's daily targets, all on the same days."""
    days = pd.DatetimeIndex(next(iter(weights.values())).index)
    if any(not w.index.equals(days) for w in weights.values()):
        raise ValueError("every variant needs targets for the same days")
    variants = {name: simulate(w) for name, w in weights.items()}
    earned = pd.DataFrame({name: excess(test.net, risk_free) for name, test in variants.items()})

    dates = decisions(days, train_months, test_months)
    folds, stretches = [], []
    for start, end in zip(dates, [*dates[1:], days[-1]], strict=True):
        # A variant that never traded has no Sharpe ratio, and is the same as holding cash.
        scores = earned.loc[:start].apply(metrics.sharpe).fillna(0.0)
        best = str(scores.idxmax())
        folds.append(Fold(start, end, best))
        # The target known on the decision date already belongs to the new choice.
        held = weights[best].loc[start:end]
        stretches.append(held if end == days[-1] else held.iloc[:-1])
    return WalkForward(folds, variants, simulate(pd.concat(stretches)))
