"""Runs a strategy built in the app through the honest tests (PREREGISTRATION.md, section 8).

The app can only ever answer "fails" or "not validated". A strategy built there has no trials of
its own on record, so its Deflated Sharpe Ratio borrows the count of other strategies and is a
diagnostic. Only scripts/register_strategies.py can reach a verdict.
"""

from dataclasses import asdict, dataclass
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

SessionVerdict = Literal["fails", "not validated"]
TIMINGS: tuple[Timing, ...] = ("next_close", "same_close")


@dataclass(frozen=True)
class Result:
    """One strategy on one panel."""

    test: pd.Series  # the figures behind the verdict
    metrics: pd.DataFrame  # by sample, portfolio and costs, in the governing mode
    timing: pd.DataFrame  # both execution modes, after costs
    holding: pd.DataFrame  # every holding period that was run
    paths: pd.DataFrame  # daily value of 1 invested, and exposures
    returns: dict[registry.Against, pd.Series]  # daily, net, above cash or above the benchmark
    trials: list[registry.Trial]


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


def evaluate(
    strategy: Strategy,
    name: str,
    config: Config,
    signals: Signals,
    policy_rate: pd.Series,
    resamples: int,
) -> Result:
    """Run every holding period in both execution modes, then test the one that was asked for."""
    marks, costs, sectors = config.validation, config.costs, config.sectors
    lab, benchmark = marks.lab, sectors.benchmark.ticker
    if strategy.hold_months not in lab.hold_months:
        raise ValueError(f"the holding period must be one of {lab.hold_months} months")
    panel: Panel = getattr(sectors.panels, name)
    window = signals.prices.loc[pd.Timestamp(panel.start) :, sectors.panel_tickers(panel)]
    if window.isna().any(axis=None):
        raise DataError(f"The {name} panel has missing prices")

    on = design.triggered(strategy, signals, lab.rsi_days)
    whole = pd.DatetimeIndex(window.index)
    wanted = {h: design.targets(strategy, on, h, whole, benchmark) for h in lab.hold_months}
    days = pd.DatetimeIndex(wanted[strategy.hold_months].index)
    split = walkforward.decisions(days, marks.min_train_months, marks.test_months)[0]
    returns = window.pct_change().loc[days]
    cash = references.risk_free(config, policy_rate, whole).loc[days]
    model = CostModel.from_config(costs, strategy.transaction_cost_bps)

    def simulate(
        targets: pd.DataFrame, timing: Timing, rule: portfolio.Rule = costs.rebalance
    ) -> engine.Backtest:
        funds = [c for c in targets if c != portfolio.CASH]
        return engine.run_aligned(
            targets, returns[funds], cash, model, rule, timing, costs.max_gross_exposure
        )

    hold_all = portfolio.constant(days, {benchmark: 1.0})
    trials, compared, books, held = [], [], {}, {}
    last = f"{days[-1]:%Y-%m-%d}"
    for timing in TIMINGS:
        market = held[timing] = simulate(hold_all, timing, "never")
        for months, targets in wanted.items():
            test = books[timing, months] = simulate(targets, timing)
            net = walkforward.excess(test.net, cash)
            active = test.net.returns - market.net.returns
            trials.append(
                registry.Trial(
                    lab.family,
                    parameters(strategy, months, name, panel, timing, config),
                    metrics.sharpe(net.loc[:split]),
                    metrics.sharpe(net.loc[net.index > split]),
                    metrics.sharpe(net),
                    last,
                    metrics.sharpe(active),
                )
            )
        ours = books[timing, strategy.hold_months]
        for title, both in (("Strategy", ours), ("XIC buy and hold", market)):
            found = metrics.summarise(both.net, market.net, cash)
            compared.append({"portfolio": title, "timing": timing, **asdict(found)})

    mine, market = books["next_close", strategy.hold_months], held["next_close"]
    equal = simulate(portfolio.equal_weight(days, list(window.columns[1:])), "next_close")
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
                rows.append({**tag, **asdict(metrics.summarise(book, theirs, cash))})
    table = pd.DataFrame(rows)

    def sharpe(sample: str, title: str, kind: str) -> float:
        row = (table["sample"] == sample) & (table["portfolio"] == title) & (table["costs"] == kind)
        return float(table.loc[row, "sharpe"].iloc[0])

    earned = pd.DataFrame(
        {h: walkforward.excess(books["next_close", h].net, cash) for h in lab.hold_months}
    )
    alike = float((earned.max(axis=1) - earned.min(axis=1)).max()) < 1e-12
    overfit = float("nan") if alike else pbo.estimate(earned, marks.cscv_blocks).probability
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
        "time_on": 100 * float(on.loc[days[0] : days[-1]].to_numpy().mean()),
        **_against_benchmark(
            _slice(mine.net, split, None), _slice(market.net, split, None), cash, config, resamples
        ),
    }
    return Result(
        pd.Series(figures),
        table,
        pd.DataFrame(compared),
        pd.DataFrame(
            {
                "hold_months": h,
                "sharpe": metrics.sharpe(earned[h]),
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
    )


def _against_benchmark(
    book: engine.Book, market: engine.Book, cash: pd.Series, config: Config, resamples: int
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
        metrics.TRADING_DAYS,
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
