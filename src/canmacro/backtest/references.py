"""The two portfolios every strategy will be compared with: the benchmark and equal weight."""

from dataclasses import asdict

import pandas as pd

from canmacro.backtest import engine, portfolio
from canmacro.backtest.costs import CostModel
from canmacro.config import Config
from canmacro.data import DataError, calendar
from canmacro.data.issuer import IssuerReturns
from canmacro.validation import metrics

ISSUER_TOLERANCE = 0.3  # points a year, from section A12 of the brief
BENCHMARK, EQUAL = "XIC buy and hold", "Equal-weight sectors"


def benchmark_backtest(
    config: Config, prices: pd.Series, policy_rate: pd.Series
) -> tuple[engine.Backtest, pd.Series]:
    """Buy the benchmark at the first close and hold it. Also returns the risk-free rate."""
    days = pd.DatetimeIndex(prices.index)
    returns = prices.pct_change().to_frame()
    cash = _risk_free(config, policy_rate, days)
    weights = portfolio.constant(days, {str(prices.name): 1.0})
    return engine.run(weights, returns, cash, CostModel.from_config(config.costs), "never"), cash


def matches_issuer(
    config: Config, prices: pd.Series, policy_rate: pd.Series, published: IssuerReturns
) -> dict[int, bool]:
    """Whether the engine's benchmark CAGR is close enough to the issuer's, for each window."""
    end, results = pd.Timestamp(published.as_of), {}
    for years, figure in sorted(published.funds[str(prices.name)].returns.items()):
        start = prices.loc[: end - pd.DateOffset(years=years)].index[-1]
        test, _ = benchmark_backtest(config, prices.loc[start:end], policy_rate)
        found = metrics.cagr(test.gross.returns, test.gross.opened)
        results[years] = abs(found - figure) <= ISSUER_TOLERANCE
    return results


def _risk_free(config: Config, policy_rate: pd.Series, days: pd.DatetimeIndex) -> pd.Series:
    annual = calendar.align_daily(policy_rate, days)
    return engine.daily_risk_free(annual, config.costs.trading_days_per_year)


def run(
    config: Config, prices: pd.DataFrame, policy_rate: pd.Series
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Metrics for both portfolios on both panels, gross and net, and yearly returns."""
    sectors, costs = config.sectors, CostModel.from_config(config.costs)
    ticker = sectors.benchmark.ticker
    rows, yearly = [], {}
    for name in ("primary", "secondary"):
        panel = getattr(sectors.panels, name)
        window = prices.loc[pd.Timestamp(panel.start) :, sectors.panel_tickers(panel)]
        if window.isna().any(axis=None):
            raise DataError(f"The {name} panel has missing prices")
        days = pd.DatetimeIndex(window.index)
        held, cash = benchmark_backtest(config, window[ticker], policy_rate)
        equal = engine.run(
            portfolio.equal_weight(days, list(window.columns[1:])),
            window.pct_change(),
            cash,
            costs,
            config.costs.rebalance,
            config.costs.max_gross_exposure,
        )
        for title, test in ((BENCHMARK, held), (EQUAL, equal)):
            for kind in ("gross", "net"):
                book = getattr(test, kind)
                found = metrics.summarise(book, getattr(held, kind), cash)
                rows.append(
                    {
                        "portfolio": title,
                        "panel": name,
                        "costs": kind,
                        "opened": f"{book.opened:%Y-%m-%d}",
                        "last": f"{book.returns.index[-1]:%Y-%m-%d}",
                        **asdict(found),
                    }
                )
            if name == "primary":
                yearly[title] = metrics.calendar_years(test.gross.returns, test.gross.opened)
    years = pd.DataFrame(yearly).rename_axis("year").reset_index()
    return pd.DataFrame(rows), years
