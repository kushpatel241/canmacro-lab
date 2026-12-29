"""Daily backtest with monthly rebalancing.

Timing: a row of weights uses what was known at that day's close, so it is moved forward one
trading day before it touches a return. A target decided on the last day of a month is traded at
that close and first earns the return of the next trading day, the first of the new month.

Between rebalances positions drift with their returns. Cash earns the risk-free rate, including
cash raised by short sales, and shorts pay the borrowing cost every day.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from canmacro.backtest.costs import FREE, CostModel
from canmacro.backtest.portfolio import CASH, Rule, check_weights, rebalance_days

Floats = NDArray[np.float64]


@dataclass(frozen=True)
class Book:
    """One simulated portfolio. Every series covers the same trading days."""

    opened: pd.Timestamp  # the close at which the first positions were bought
    returns: pd.Series
    turnover: pd.Series  # sum of absolute weight changes; zero when there is no rebalance
    transaction_costs: pd.Series  # share of portfolio value
    borrow_costs: pd.Series
    gross_exposure: pd.Series  # at the start of each day
    net_exposure: pd.Series


@dataclass(frozen=True)
class Backtest:
    gross: Book  # before any cost
    net: Book  # after transaction and borrowing costs


def daily_risk_free(annual_percent: pd.Series, days_per_year: int) -> pd.Series:
    """Return on cash each day, from the annual rate in force at the previous close."""
    return annual_percent.shift(1) / 100 / days_per_year


def simulate(
    weights: pd.DataFrame,
    returns: pd.DataFrame,
    risk_free: pd.Series,
    costs: CostModel,
    rule: Rule,
    max_gross: float = 1.0,
) -> Book:
    """Run one portfolio. `weights` must hold a target for every day in `returns`."""
    check_weights(weights, max_gross)
    funds = [c for c in weights if c != CASH]
    if not weights.index.equals(returns.index) or not weights.index.equals(risk_free.index):
        raise ValueError("weights, returns and the risk-free rate must cover the same days")

    known = weights.shift(1).iloc[1:]  # no lookahead: act on the previous close
    days = pd.DatetimeIndex(known.index)
    moves = returns.loc[days, funds].to_numpy(dtype=np.float64)
    interest = risk_free.loc[days].to_numpy(dtype=np.float64)
    if not (np.isfinite(moves).all() and np.isfinite(interest).all()):
        raise ValueError("returns or the risk-free rate have missing values")
    targets = known[funds].to_numpy(dtype=np.float64)
    target_cash = known[CASH].to_numpy(dtype=np.float64)

    trades = days.get_indexer(rebalance_days(days, rule))
    day_returns, turnover, fees, borrow, gross, net = np.zeros((6, len(days)))
    held = np.zeros(len(funds))
    for start, end in zip(trades, [*trades[1:], len(days)], strict=True):
        # Values are relative to the portfolio's value just before this rebalance.
        traded = np.abs(targets[start] - held).sum()
        fee = costs.transaction_rate * traded
        opening = (1 - fee) * targets[start]
        positions = opening * np.cumprod(1 + moves[start:end], axis=0)
        before = np.vstack([opening, positions[:-1]])
        charge = costs.borrow_daily * -np.minimum(before, 0).sum(axis=1)
        growth = np.cumprod(1 + interest[start:end])
        cash = growth * ((1 - fee) * target_cash[start] - np.cumsum(charge / growth))
        value = positions.sum(axis=1) + cash
        if (value <= 0).any():
            opened_on = pd.Timestamp(known.index.to_numpy()[start])
            raise ValueError(f"the portfolio lost everything after {opened_on:%Y-%m-%d}")
        previous = np.append(1.0, value[:-1])
        opening_value = np.append(1 - fee, value[:-1])
        span = slice(start, end)
        day_returns[span] = value / previous - 1
        turnover[start], fees[start] = traded, fee
        borrow[span] = charge / previous
        gross[span] = np.abs(before).sum(axis=1) / opening_value
        net[span] = before.sum(axis=1) / opening_value
        held = positions[-1] / value[-1]

    def series(values: Floats) -> pd.Series:
        return pd.Series(values, index=days)

    return Book(
        pd.Timestamp(weights.index[0]),
        *(series(v) for v in (day_returns, turnover, fees, borrow, gross, net)),
    )


def run(
    weights: pd.DataFrame,
    returns: pd.DataFrame,
    risk_free: pd.Series,
    costs: CostModel,
    rule: Rule,
    max_gross: float = 1.0,
) -> Backtest:
    """The same strategy before and after costs."""
    return Backtest(
        simulate(weights, returns, risk_free, FREE, rule, max_gross),
        simulate(weights, returns, risk_free, costs, rule, max_gross),
    )
