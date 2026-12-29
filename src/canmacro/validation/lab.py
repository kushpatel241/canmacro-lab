"""Runs a strategy built in the app through the honest tests (PREREGISTRATION.md, sections 8, 9).

The app can only ever answer "fails" or "not validated". A strategy built there has no trials of
its own on record, so its Deflated Sharpe Ratio borrows the count of other strategies and is a
diagnostic. Only scripts/register_strategies.py can reach a verdict.
"""

from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from typing import Literal

import numpy as np
import pandas as pd

from canmacro.backtest import engine, portfolio, references
from canmacro.backtest import strategy as design
from canmacro.backtest.costs import CostModel
from canmacro.backtest.portfolio import Timing
from canmacro.backtest.strategy import Signals, Strategy
from canmacro.config import Config, Panel, ValidationConfig
from canmacro.data import DataError
from canmacro.validation import bootstrap, metrics, pbo, registry, walkforward
from canmacro.validation.market import Market, Monthly

SessionVerdict = Literal["fails", "not validated"]
TIMINGS: tuple[Timing, ...] = ("next_close", "same_close")


@dataclass(frozen=True)
class Result:
    """One strategy on one panel."""

    test: pd.Series  # the figures behind the verdict
    metrics: pd.DataFrame  # by sample, portfolio and costs, in the governing mode
    timing: pd.DataFrame  # both execution modes, after costs
    holding: pd.DataFrame  # every holding period that was run
    paths: pd.DataFrame  # value of 1 invested, and exposures
    returns: dict[registry.Against, pd.Series]  # net, above cash or above the benchmark
    trials: list[registry.Trial]
    periods: int  # returns per year: 252 or 12


Simulate = Callable[[pd.DataFrame, Timing, portfolio.Rule], engine.Backtest]


@dataclass(frozen=True)
class _Setup:
    """What differs between the daily and the monthly version."""

    wanted: dict[int, pd.DataFrame]  # target weights for each holding period
    tickers: list[str]  # benchmark first
    cash: pd.Series
    simulate: Simulate
    rule: portfolio.Rule  # how often the strategy trades
    timings: tuple[Timing, ...]
    periods: int
    time_on: float


def _slice(book: engine.Book, start: pd.Timestamp | None, end: pd.Timestamp | None) -> engine.Book:
    """Part of a book: after the close of `start`, up to and including `end`."""
    keep = np.ones(len(book.returns), dtype=bool)
    if start is not None:
        keep &= np.asarray(book.returns.index > start)
    if end is not None:
        keep &= np.asarray(book.returns.index <= end)
    return engine.Book(
        start if start is not None else book.opened,
        book.returns[keep],
        book.turnover[keep],
        book.transaction_costs[keep],
        book.borrow_costs[keep],
        book.gross_exposure[keep],
        book.net_exposure[keep],
    )


def parameters(
    strategy: Strategy, hold_months: int, name: str, panel: Panel, timing: Timing, config: Config
) -> dict[str, object]:
    """Everything that defines one configuration, sample included."""
    return {
        **strategy.model_dump(),
        "hold_months": hold_months,
        "panel": name,
        "panel_start": panel.start.isoformat(),
        "timing": timing,
        "rebalance": config.costs.rebalance,
        "borrow_cost_annual": config.costs.borrow_cost_annual,
        "short_rebate_share": config.costs.short_rebate_share,
    }


def available(strategy: Strategy, name: str, config: Config) -> bool:
    """Whether a panel has every sector the strategy uses."""
    panel: Panel = getattr(config.sectors.panels, name)
    return design.panel_has(strategy, config.sectors.panel_tickers(panel))


def run(
    strategy: Strategy, name: str, config: Config, data: Market | Monthly, resamples: int
) -> Result:
    """Test a strategy on the version of the data it was built for."""
    if isinstance(data, Monthly) != (strategy.basis == "monthly"):
        raise ValueError(f"a {strategy.basis} strategy needs {strategy.basis} data")
    if isinstance(data, Monthly):
        return evaluate_monthly(strategy, name, config, data, resamples)
    return evaluate(strategy, name, config, data.signals, data.policy_rate, resamples)


def evaluate(
    strategy: Strategy,
    name: str,
    config: Config,
    signals: Signals,
    policy_rate: pd.Series,
    resamples: int,
) -> Result:
    """The daily version: every holding period in both execution modes."""
    costs, sectors, lab = config.costs, config.sectors, config.validation.lab
    panel: Panel = getattr(sectors.panels, name)
    window = signals.prices.loc[pd.Timestamp(panel.start) :, sectors.panel_tickers(panel)]
    if window.isna().any(axis=None):
        raise DataError(f"The {name} panel has missing prices")
    on = design.triggered(strategy, signals, lab.rsi_days)
    whole = pd.DatetimeIndex(window.index)
    benchmark = sectors.benchmark.ticker
    wanted = {h: design.targets(strategy, on, h, whole, benchmark) for h in lab.hold_months}
    days = pd.DatetimeIndex(wanted[lab.hold_months[0]].index)
    returns = window.pct_change().loc[days]
    cash = references.risk_free(config, policy_rate, whole).loc[days]
    model = CostModel.from_config(costs, strategy.transaction_cost_bps)

    def simulate(targets: pd.DataFrame, timing: Timing, rule: portfolio.Rule) -> engine.Backtest:
        funds = [c for c in targets if c != portfolio.CASH]
        return engine.run_aligned(
            targets, returns[funds], cash, model, rule, timing, costs.max_gross_exposure
        )

    time_on = 100 * float(on.loc[days[0] : days[-1]].to_numpy().mean())
    setup = _Setup(
        wanted,
        list(window.columns),
        cash,
        simulate,
        costs.rebalance,
        TIMINGS,
        metrics.TRADING_DAYS,
        time_on,
    )
    return _test(strategy, name, config, setup, resamples)


def evaluate_monthly(
    strategy: Strategy, name: str, config: Config, data: Monthly, resamples: int
) -> Result:
    """The published version: one return a month, from one trade day's close to the next.

    Rows are trade days. The one-day wait after a signal is already in them, so a row's target
    earns the next row's return, which is the engine's shorter delay.
    """
    costs, sectors, lab = config.costs, config.sectors, config.validation.lab
    panel: Panel = getattr(sectors.panels, name)
    on = design.triggered_monthly(strategy, data.signals)
    every = pd.DatetimeIndex(data.signals.above.index)
    ends = every[every >= pd.Timestamp(panel.start)]
    benchmark = sectors.benchmark.ticker
    wanted = {h: design.targets(strategy, on, h, ends, benchmark) for h in lab.hold_months}
    ends = pd.DatetimeIndex(wanted[lab.hold_months[0]].index)
    days = pd.DatetimeIndex(data.returns.index[every.get_indexer(ends)])
    wanted = {h: w.set_axis(days) for h, w in wanted.items()}
    returns, cash = data.returns.loc[days, sectors.panel_tickers(panel)], data.cash.loc[days]
    if returns.iloc[1:].isna().any(axis=None):
        raise DataError(f"The {name} panel has missing returns")
    model = CostModel.from_config(costs, strategy.transaction_cost_bps)
    model = replace(model, borrow_daily=costs.borrow_cost_annual / metrics.MONTHS)

    def simulate(targets: pd.DataFrame, timing: Timing, rule: portfolio.Rule) -> engine.Backtest:
        funds = [c for c in targets if c != portfolio.CASH]
        gross = costs.max_gross_exposure
        return engine.run(targets, returns[funds], cash, model, rule, "same_close", gross)

    time_on = 100 * float(on.loc[ends[0] : ends[-1]].to_numpy().mean())
    # Every row is a trade day, so "daily" means at every row.
    setup = _Setup(
        wanted,
        list(returns.columns),
        cash,
        simulate,
        "daily",
        ("next_close",),
        metrics.MONTHS,
        time_on,
    )
    return _test(strategy, name, config, setup, resamples)


def _test(strategy: Strategy, name: str, config: Config, setup: _Setup, resamples: int) -> Result:
    """Run every holding period in every mode, then test the one that was asked for."""
    marks, sectors, lab = config.validation, config.sectors, config.validation.lab
    if strategy.hold_months not in lab.hold_months:
        raise ValueError(f"the holding period must be one of {lab.hold_months} months")
    panel: Panel = getattr(sectors.panels, name)
    benchmark, cash, periods = sectors.benchmark.ticker, setup.cash, setup.periods
    wanted, simulate = setup.wanted, setup.simulate
    days = pd.DatetimeIndex(wanted[strategy.hold_months].index)
    split = walkforward.decisions(days, marks.min_train_months, marks.test_months)[0]

    hold_all = portfolio.constant(days, {benchmark: 1.0})
    trials, compared, books, held = [], [], {}, {}
    last = f"{days[-1]:%Y-%m-%d}"
    for timing in setup.timings:
        market = held[timing] = simulate(hold_all, timing, "never")
        for months, targets in wanted.items():
            test = books[timing, months] = simulate(targets, timing, setup.rule)
            net = walkforward.excess(test.net, cash)
            active = test.net.returns - market.net.returns
            trials.append(
                registry.Trial(
                    lab.family,
                    parameters(strategy, months, name, panel, timing, config),
                    metrics.sharpe(net.loc[:split], periods),
                    metrics.sharpe(net.loc[net.index > split], periods),
                    metrics.sharpe(net, periods),
                    last,
                    metrics.sharpe(active, periods),
                )
            )
        ours = books[timing, strategy.hold_months]
        for title, both in (("Strategy", ours), ("XIC buy and hold", market)):
            found = metrics.summarise(both.net, market.net, cash, periods)
            compared.append({"portfolio": title, "timing": timing, **asdict(found)})

    mine, market = books["next_close", strategy.hold_months], held["next_close"]
    equal = simulate(portfolio.equal_weight(days, setup.tickers[1:]), "next_close", setup.rule)
    rows = []
    for sample, start, end in (
        ("First 60 months", None, split),
        ("Later months", split, None),
        ("Whole period", None, None),
    ):
        for kind in ("gross", "net"):
            theirs = _slice(getattr(market, kind), start, end)
            for title, source in (
                ("Strategy", mine),
                ("XIC buy and hold", market),
                ("Equal-weight sectors", equal),
            ):
                book = theirs if source is market else _slice(getattr(source, kind), start, end)
                tag = {"sample": sample, "portfolio": title, "costs": kind}
                rows.append({**tag, **asdict(metrics.summarise(book, theirs, cash, periods))})
    table = pd.DataFrame(rows)

    def sharpe(sample: str, title: str, kind: str) -> float:
        row = (table["sample"] == sample) & (table["portfolio"] == title) & (table["costs"] == kind)
        return float(table.loc[row, "sharpe"].iloc[0])

    earned = pd.DataFrame(
        {h: walkforward.excess(books["next_close", h].net, cash) for h in lab.hold_months}
    )
    alike = float((earned.max(axis=1) - earned.min(axis=1)).max()) < 1e-12
    overfit = (
        float("nan") if alike else pbo.estimate(earned, marks.cscv_blocks, periods).probability
    )
    figures = {
        "panel": name,
        "opened": f"{mine.net.opened:%Y-%m-%d}",
        "split": f"{split:%Y-%m-%d}",
        "last": last,
        "in_sample_sharpe": sharpe("First 60 months", "Strategy", "gross"),
        "benchmark_in_sample": sharpe("First 60 months", "XIC buy and hold", "gross"),
        "out_of_sample_gross": sharpe("Later months", "Strategy", "gross"),
        "out_of_sample_net": sharpe("Later months", "Strategy", "net"),
        "benchmark_out_of_sample": sharpe("Later months", "XIC buy and hold", "net"),
        "pbo": overfit,
        "time_on": setup.time_on,
        **_against_benchmark(
            _slice(mine.net, split, None),
            _slice(market.net, split, None),
            cash,
            config,
            resamples,
            periods,
        ),
    }
    return Result(
        pd.Series(figures),
        table,
        pd.DataFrame(compared),
        pd.DataFrame(
            {
                "hold_months": h,
                "sharpe": metrics.sharpe(earned[h], periods),
                "cagr": metrics.cagr(books["next_close", h].net.returns, mine.net.opened),
                "benchmark": metrics.cagr(market.net.returns, market.net.opened),
            }
            for h in lab.hold_months
        ),
        pd.DataFrame(
            {
                "strategy": metrics.growth(mine.net.returns, mine.net.opened),
                "benchmark": metrics.growth(market.net.returns, market.net.opened),
                "gross_exposure": mine.net.gross_exposure,
                "net_exposure": mine.net.net_exposure,
            }
        ),
        {
            "cash": earned[strategy.hold_months],
            "benchmark": mine.net.returns - market.net.returns,
        },
        trials,
        periods,
    )


def _against_benchmark(
    book: engine.Book,
    market: engine.Book,
    cash: pd.Series,
    config: Config,
    resamples: int,
    periods: int,
) -> dict[str, float]:
    """Bootstrap comparison of Sharpe ratios, or no figures when the strategy never moved."""
    names = ("difference", "difference_low", "difference_high", "sharpe_low", "sharpe_high")
    if np.isnan(metrics.sharpe(walkforward.excess(book, cash))):
        return dict.fromkeys((*names, "p_value"), float("nan"))
    found = bootstrap.compare_sharpes(
        book.returns.to_numpy(dtype=np.float64),
        market.returns.to_numpy(dtype=np.float64),
        cash.loc[book.returns.index].to_numpy(dtype=np.float64),
        metrics.years(book),
        periods,
        resamples,
        config.costs.random_seed,
    )
    gap = found.difference
    figures = (found.observed, gap.low, gap.high, found.sharpe.low, found.sharpe.high)
    return {**dict(zip(names, figures, strict=True)), "p_value": found.p_value}


def failures(test: pd.Series, marks: ValidationConfig) -> list[str]:
    """What a session-built strategy missed. The Deflated Sharpe Ratio is not among the tests."""
    found = []
    if pd.isna(test["p_value"]):
        found.append("its returns never varied in the later months, so nothing can be compared")
    elif not test["p_value"] < marks.max_p_value:
        found.append(
            "its Sharpe ratio in the later months is not shown to be better than XIC's "
            f"(p = {test['p_value']:.2f}; below {marks.max_p_value:.2f} is needed)"
        )
    if pd.isna(test["pbo"]):
        found.append("the holding period makes no difference, so overfitting cannot be measured")
    elif not test["pbo"] < marks.max_pbo:
        found.append(
            "the holding period that looked best too often fell in the bottom half afterwards "
            f"(PBO = {test['pbo']:.2f}; below {marks.max_pbo:.2f} is needed)"
        )
    return found


def session_verdict(test: pd.Series, marks: ValidationConfig) -> SessionVerdict:
    """There is no third answer, whatever the figures say."""
    return "fails" if failures(test, marks) else "not validated"
