"""Performance metrics, with the conventions fixed in section A3 of the brief.

Sharpe, Sortino and volatility use daily returns and sqrt(252), or monthly returns and sqrt(12)
where only those can be published (PREREGISTRATION.md, section 9). CAGR uses calendar time, the
convention fund companies publish. The risk-free rate is the Bank of Canada overnight target.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from canmacro.backtest.engine import Book

TRADING_DAYS = 252
MONTHS = 12
DAYS_PER_YEAR = 365.25
FLAT = 1e-12  # returns that vary less than this differ only by rounding


@dataclass(frozen=True)
class Metrics:
    """Percentages, apart from the ratios and turnover."""

    cagr: float
    volatility: float
    sharpe: float
    sortino: float
    max_drawdown: float
    calmar: float
    hit_rate: float  # share of full calendar months ahead of the benchmark
    turnover: float  # one-way, times the portfolio per year
    cost_bps: float  # transaction and borrowing costs per year


def growth(returns: pd.Series, opened: pd.Timestamp) -> pd.Series:
    """Value of 1 invested at the opening close."""
    path = (1 + returns).cumprod()
    whole: pd.Series = pd.concat([pd.Series([1.0], index=[opened]), path])
    return whole


def years(book: Book) -> float:
    return float((book.returns.index[-1] - book.opened).days / DAYS_PER_YEAR)


def cagr(returns: pd.Series, opened: pd.Timestamp) -> float:
    span = (returns.index[-1] - opened).days / DAYS_PER_YEAR
    return float(100 * ((1 + returns).prod() ** (1 / span) - 1))


def sharpe(excess: pd.Series, periods: int = TRADING_DAYS) -> float:
    spread = excess.std(ddof=1)
    return float(excess.mean() / spread * np.sqrt(periods)) if spread > FLAT else float("nan")


def sortino(excess: pd.Series, periods: int = TRADING_DAYS) -> float:
    """Like Sharpe, but only shortfalls below the risk-free rate count as risk."""
    downside = float(np.sqrt((np.minimum(excess, 0) ** 2).mean()))
    if downside <= FLAT:
        return float("nan")
    return float(excess.mean() / downside * np.sqrt(periods))


def max_drawdown(returns: pd.Series, opened: pd.Timestamp) -> float:
    path = growth(returns, opened)
    return float(100 * (path / path.cummax() - 1).min())


def monthly(returns: pd.Series, opened: pd.Timestamp) -> pd.Series:
    """Percent return of each calendar month held from its first to its last trading day.

    The month in progress at the end is left out, and so is a month entered part-way.
    """
    days = pd.DatetimeIndex(returns.index)
    result = 100 * ((1 + returns).groupby(days.to_period("M")).prod() - 1)
    first, last = days[0].to_period("M"), days[-1].to_period("M")
    if opened.to_period("M") == first:
        result = result.drop(first)
    if days[-1] < days[-1] + pd.offsets.BMonthEnd(0) and last in result.index:
        result = result.drop(last)
    return result


def calendar_years(returns: pd.Series, opened: pd.Timestamp) -> pd.Series:
    """Percent return of each full calendar year."""
    months = monthly(returns, opened)
    by_year = (1 + months / 100).groupby(pd.PeriodIndex(months.index).year)
    return (100 * (by_year.prod() - 1))[by_year.size() == 12]


def summarise(
    book: Book, benchmark: Book, risk_free: pd.Series, periods: int = TRADING_DAYS
) -> Metrics:
    """Metrics for one book. Pass the book itself as the benchmark to describe the benchmark."""
    excess = book.returns - risk_free.loc[book.returns.index]
    span = years(book)
    ours, theirs = book.returns, benchmark.returns
    if periods != MONTHS:
        ours, theirs = monthly(ours, book.opened), monthly(theirs, benchmark.opened)
    return_, fall = cagr(book.returns, book.opened), max_drawdown(book.returns, book.opened)
    return Metrics(
        cagr=return_,
        volatility=float(100 * book.returns.std(ddof=1) * np.sqrt(periods)),
        sharpe=sharpe(excess, periods),
        sortino=sortino(excess, periods),
        max_drawdown=fall,
        calmar=return_ / abs(fall) if fall else float("nan"),
        hit_rate=float("nan") if book is benchmark else float(100 * (ours > theirs).mean()),
        turnover=float(book.turnover.sum() / span),
        cost_bps=float(1e4 * (book.transaction_costs + book.borrow_costs).sum() / span),
    )
