"""Daily backtest with monthly rebalancing.

Timing: a row of weights uses what was known at that day's close. It is traded either in that
closing auction (`same_close`) or at the next day's close (`next_close`), and first earns the
return of the day after the trade. So it is moved forward by one trading day or by two before it
touches a return. With monthly rebalancing, a target decided on the last day of a month is traded
at that close, or at the close of the new month's first trading day.

Between rebalances positions drift with their returns. Cash earns the risk-free rate, except for
the proceeds of short sales, which earn only `rebate_share` of it. Shorts also pay the borrowing
cost every day.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from canmacro.backtest.costs import CostModel
from canmacro.backtest.portfolio import (
    CASH,
    DELAY,
    Rule,
    Timing,
    check_weights,
    rebalance_days,
)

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
    timing: Timing,
    max_gross: float = 1.0,
) -> Book:
    """Run one portfolio. `weights` must hold a target for every day in `returns`."""
    check_weights(weights, max_gross)
    funds = [c for c in weights if c != CASH]
    if not weights.index.equals(returns.index) or not weights.index.equals(risk_free.index):
        raise ValueError("weights, returns and the risk-free rate must cover the same days")

    # No lookahead: a decision first earns a return one or two trading days after it was made.
    delay = DELAY[timing]
    known = weights.shift(delay).iloc[delay:]
    days = pd.DatetimeIndex(known.index)
    moves = returns.loc[days, funds].to_numpy(dtype=np.float64)
    interest = risk_free.loc[days].to_numpy(dtype=np.float64)
    if not (np.isfinite(moves).all() and np.isfinite(interest).all()):
        raise ValueError("returns or the risk-free rate have missing values")
    targets = known[funds].to_numpy(dtype=np.float64)
    target_cash = known[CASH].to_numpy(dtype=np.float64)

    # The calendar follows the day after each decision, whichever close the trade waits for.
    after = pd.DatetimeIndex(weights.index)[1 : len(days) + 1]
    trades = after.get_indexer(rebalance_days(after, rule))
    day_returns, turnover, fees, borrow, gross, net = np.zeros((6, len(days)))
    held = np.zeros(len(funds))
    for start, end in zip(trades, [*trades[1:], len(days)], strict=True):
        # Values are relative to the portfolio's value just before this rebalance.
        traded = np.abs(targets[start] - held).sum()
        fee = costs.transaction_rate * traded
        opening = (1 - fee) * targets[start]
        positions = opening * np.cumprod(1 + moves[start:end], axis=0)
        before = np.vstack([opening, positions[:-1]])
        short = -np.minimum(before, 0).sum(axis=1)
        charge = costs.borrow_daily * short
        unpaid = (1 - costs.rebate_share) * interest[start:end] * short
        growth = np.cumprod(1 + interest[start:end])
        cash = growth * ((1 - fee) * target_cash[start] - np.cumsum((charge + unpaid) / growth))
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
        pd.Timestamp(weights.index.to_numpy()[delay - 1]),
        *(series(v) for v in (day_returns, turnover, fees, borrow, gross, net)),
    )


def run(
    weights: pd.DataFrame,
    returns: pd.DataFrame,
    risk_free: pd.Series,
    costs: CostModel,
    rule: Rule,
    timing: Timing,
    max_gross: float = 1.0,
) -> Backtest:
    """The same strategy before and after costs."""
    return Backtest(
        simulate(weights, returns, risk_free, costs.before_costs(), rule, timing, max_gross),
        simulate(weights, returns, risk_free, costs, rule, timing, max_gross),
    )


def run_aligned(
    weights: pd.DataFrame,
    returns: pd.DataFrame,
    risk_free: pd.Series,
    costs: CostModel,
    rule: Rule,
    timing: Timing,
    max_gross: float = 1.0,
) -> Backtest:
    """One execution mode, over the days that both modes can cover.

    Waiting a day opens the portfolio a day later, so `same_close` starts a day later here too.
    Only the timing then differs. For a price signal, same_close is shown only to measure the
    bias. It is not achievable.
    """
    skip = DELAY["next_close"] - DELAY[timing]
    parts = weights.iloc[skip:], returns.iloc[skip:], risk_free.iloc[skip:]
    return run(*parts, costs, rule, timing, max_gross)


def run_both(
    weights: pd.DataFrame,
    returns: pd.DataFrame,
    risk_free: pd.Series,
    costs: CostModel,
    rule: Rule,
    max_gross: float = 1.0,
) -> dict[Timing, Backtest]:
    """Both execution modes over exactly the same days, the default mode first."""
    timings: tuple[Timing, ...] = ("next_close", "same_close")
    return {t: run_aligned(weights, returns, risk_free, costs, rule, t, max_gross) for t in timings}
