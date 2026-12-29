"""The live record: one row per trading day, never changed afterwards.

The ledger replays the saved signals through the same engine as the backtest. A signal is traded at
the next day's close, so the first row is for the second trading day after the first signal.
"""

import io
import json
import logging
import os
from pathlib import Path

import pandas as pd

from canmacro.backtest import engine, portfolio, references
from canmacro.backtest import strategy as design
from canmacro.backtest.costs import CostModel
from canmacro.backtest.strategy import Signals, Strategy
from canmacro.config import ROOT, Config
from canmacro.data import DataError

log = logging.getLogger(__name__)
PATH = ROOT / "live" / "ledger.csv"
COLUMNS = [
    "date",
    "target_weights",  # JSON: the target last traded, which these returns come from
    "portfolio_return",
    "benchmark_return",
    "portfolio_cumulative",
    "benchmark_cumulative",
    "backtest_return",  # the rule rerun on that day's data, revisions included
]
HEADER = ",".join(COLUMNS) + "\n"
RESTATED = 5e-5  # a recomputed return this far from its row is worth a warning


def read(path: Path = PATH) -> pd.DataFrame:
    rows = pd.read_csv(path, parse_dates=["date"])
    if list(rows.columns) != COLUMNS:
        raise DataError(f"{path} has unexpected columns: {list(rows.columns)}")
    if not (rows["date"].is_monotonic_increasing and rows["date"].is_unique):
        raise DataError(f"{path} has dates out of order")
    return rows


def check_extends(before: str, after: str) -> None:
    """Raise unless `after` is `before` with lines added at the end."""
    if not after.startswith(before) or not before.endswith("\n"):
        raise DataError("The ledger is append-only, but earlier rows were changed")


def compute(
    signals: pd.DataFrame,
    strategy: Strategy,
    data: Signals,
    policy_rate: pd.Series,
    config: Config,
) -> pd.DataFrame:
    """Returns for every day the saved signals can explain, after costs.

    On a day without a signal file the last one stays in force. `data` holds the prices of the
    benchmark and the rule's sectors, and the regimes and events as they look today.
    """
    costs, benchmark = config.costs, config.sectors.benchmark.ticker
    days = pd.DatetimeIndex(data.prices.index)
    if not signals.index.isin(days).all():
        raise DataError("a signal is dated on a day without prices")
    live = days[days >= signals.index[0]]
    if len(live) <= portfolio.DELAY["next_close"]:
        return pd.DataFrame(columns=COLUMNS)
    returns = data.prices.pct_change(fill_method=None)
    cash = references.risk_free(config, policy_rate, days)
    model = CostModel.from_config(costs, strategy.transaction_cost_bps)

    def simulate(targets: pd.DataFrame, rule: portfolio.Rule) -> pd.Series:
        funds, over = [c for c in targets if c != portfolio.CASH], targets.index
        moves, interest = returns.loc[over, funds], cash.loc[over]
        limit = costs.max_gross_exposure
        return engine.simulate(targets, moves, interest, model, rule, "next_close", limit).returns

    wanted = signals.reindex(live, method="ffill")
    ours = simulate(wanted, costs.rebalance)
    market = simulate(portfolio.constant(live, {benchmark: 1.0}), "never")
    on = design.triggered(strategy, data, config.validation.lab.rsi_days)
    history = design.targets(strategy, on, strategy.hold_months, days, benchmark)
    tested = simulate(history, costs.rebalance)
    # The target in force is the one decided the day before the last rebalance.
    traded = portfolio.rebalance_days(live[1 : len(ours) + 1], costs.rebalance)
    decided = wanted.shift(1).loc[traded]
    held = decided.reindex(live[1:], method="ffill").shift(1).loc[ours.index]
    return pd.DataFrame(
        {
            "date": ours.index,
            "target_weights": [
                json.dumps({str(k): round(float(v), 6) for k, v in row.items() if v})
                for _, row in held.iterrows()
            ],
            "portfolio_return": ours.to_numpy(),
            "benchmark_return": market.to_numpy(),
            "backtest_return": tested.reindex(ours.index).to_numpy(),
        }
    )


def extend(before: str, computed: pd.DataFrame) -> str:
    """The ledger's text with the new days added. Earlier rows are compared, never corrected."""
    if computed.empty:
        return before
    known = pd.read_csv(io.StringIO(before))
    ours, theirs = 1.0, 1.0
    last = ""
    if len(known):
        ours, theirs = (
            float(known[c].iloc[-1]) for c in ("portfolio_cumulative", "benchmark_cumulative")
        )
        last = str(known["date"].iloc[-1])
        again = computed.set_index(computed["date"].dt.strftime("%Y-%m-%d"))
        for column in ("portfolio_return", "benchmark_return"):
            gap = (again[column].reindex(known["date"]).to_numpy() - known[column]).abs()
            if (gap > RESTATED).any():
                log.warning(
                    "%s: today's data gives other values for %d old rows, which stay as "
                    "they were recorded",
                    column,
                    int((gap > RESTATED).sum()),
                )
    text = before
    for row in computed.to_dict("records"):
        day = f"{row['date']:%Y-%m-%d}"
        if day <= last:
            continue
        mine, market = round(row["portfolio_return"], 6), round(row["benchmark_return"], 6)
        ours, theirs = round(ours * (1 + mine), 8), round(theirs * (1 + market), 8)
        weights = '"' + row["target_weights"].replace('"', '""') + '"'
        tested = f"{row['backtest_return']:.6f}"
        text += f"{day},{weights},{mine:.6f},{market:.6f},{ours:.8f},{theirs:.8f},{tested}\n"
    check_extends(before, text)
    return text


def save(text: str, path: Path = PATH) -> None:
    check_extends(path.read_text(encoding="utf-8"), text)
    partial = path.with_suffix(".partial")
    partial.write_text(text, encoding="utf-8", newline="\n")
    os.replace(partial, path)
