"""Runs a strategy family through every honest test and states a verdict.

Every variant is recorded in the trial registry before the Deflated Sharpe Ratio reads its count,
so nothing can be tested without being counted. Only derived statistics are saved, never prices or
daily returns.
"""

import datetime as dt
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from pathlib import Path

import numpy as np
import pandas as pd

from canmacro.backtest import engine, portfolio, references, rules
from canmacro.backtest.costs import CostModel
from canmacro.backtest.portfolio import Timing
from canmacro.config import ROOT, Config, ValidationConfig
from canmacro.data import DataError
from canmacro.features.study import input_hash
from canmacro.validation import (
    bootstrap,
    deflated_sharpe,
    metrics,
    pbo,
    registry,
    walkforward,
)

RESULTS = ROOT / "data" / "results"
PANELS = ("primary", "secondary")
TIMINGS: tuple[Timing, ...] = ("next_close", "same_close")
CRISIS = ("2008-01-01", "2009-12-31")
TABLES = (
    "strategy_tests",
    "strategy_folds",
    "strategy_variants",
    "strategy_metrics",
    "strategy_periods",
)


@dataclass(frozen=True)
class Assessment:
    strategy_tests: pd.DataFrame  # one row per panel and execution mode
    strategy_folds: pd.DataFrame  # every walk-forward choice
    strategy_variants: pd.DataFrame  # every configuration, good or bad
    strategy_metrics: pd.DataFrame  # in-sample and out-of-sample, beside the references
    strategy_periods: pd.DataFrame  # what the calendar does to in-sample and out-of-sample
    meta: dict[str, object]


def failures(test: pd.Series, marks: ValidationConfig) -> list[str]:
    """What a strategy did not pass, in plain words. Empty only if it passed everything."""
    found = []
    if not test["p_value"] < marks.max_p_value:
        found.append(
            "its out-of-sample Sharpe ratio is not shown to be better than XIC's "
            f"(p = {test['p_value']:.2f}; below {marks.max_p_value:.2f} is needed)"
        )
    if not test["pbo"] < marks.max_pbo:
        found.append(
            f"the best past setting too often fell in the bottom half afterwards (PBO = "
            f"{test['pbo']:.2f}; below {marks.max_pbo:.2f} is needed)"
        )
    if not test["benchmark_probability"] > marks.min_deflated_sharpe:
        found.append(
            f"after {test['benchmark_trials']} trials, luck could explain its best return above "
            f"XIC's (DSR vs benchmark = {test['benchmark_probability']:.2f}; above "
            f"{marks.min_deflated_sharpe:.2f} is needed)"
        )
    return found


def verdict(test: pd.Series, marks: ValidationConfig) -> str:
    if test["pbo"] >= marks.overfit_pbo:
        return "this result is likely overfit"
    failed = len(failures(test, marks))
    if failed:
        return f"this strategy fails {failed} of 3 tests, so it is not shown to work"
    return "this strategy passes all 3 tests, which is not proof that it will keep working"


@dataclass(frozen=True)
class Run:
    """One family on one panel in one execution mode, beside its references."""

    panel: str
    timing: Timing
    walk: walkforward.WalkForward
    benchmark: engine.Backtest  # over all days
    benchmark_later: engine.Backtest  # over the out-of-sample days only
    equal_weight_later: engine.Backtest
    risk_free: pd.Series

    @property
    def tag(self) -> dict[str, object]:
        return {"panel": self.panel, "timing": self.timing}

    def excess(self, book: engine.Book) -> pd.Series:
        return walkforward.excess(book, self.risk_free)

    def active(self, book: engine.Book) -> pd.Series:
        """Daily net return above the benchmark's, on the same days."""
        result: pd.Series = book.returns - self.benchmark.net.returns.loc[book.returns.index]
        return result

    def sharpe(self, book: engine.Book) -> float:
        return metrics.sharpe(self.excess(book))


def _run(
    config: Config,
    window: pd.DataFrame,
    policy_rate: pd.Series,
    weights: Mapping[str, pd.DataFrame],
    panel: str,
    timing: Timing,
) -> Run:
    days = pd.DatetimeIndex(window.index)
    cash, returns = references.risk_free(config, policy_rate, days), window.pct_change()
    costs, marks = config.costs, config.validation
    model, limit = CostModel.from_config(costs), costs.max_gross_exposure

    def simulate(targets: pd.DataFrame, rule: portfolio.Rule = costs.rebalance) -> engine.Backtest:
        on = targets.index
        return engine.run_aligned(
            targets, returns.loc[on], cash.loc[on], model, rule, timing, limit
        )

    walk = walkforward.run(weights, simulate, cash, marks.min_train_months, marks.test_months)
    held = portfolio.constant(days, {config.sectors.benchmark.ticker: 1.0})
    later = days[days >= walk.folds[0].decided]
    return Run(
        panel,
        timing,
        walk,
        simulate(held, "never"),
        simulate(held.loc[later], "never"),
        simulate(portfolio.equal_weight(later, list(window.columns[1:]))),
        cash,
    )


def _until(book: engine.Book, day: pd.Timestamp) -> engine.Book:
    """The part of a book known at one close."""
    return engine.Book(
        book.opened,
        book.returns.loc[:day],
        book.turnover.loc[:day],
        book.transaction_costs.loc[:day],
        book.borrow_costs.loc[:day],
        book.gross_exposure.loc[:day],
        book.net_exposure.loc[:day],
    )


def deflated_from(test: pd.Series, against: registry.Against) -> deflated_sharpe.Deflated:
    """Rebuild one Deflated Sharpe from a saved row."""
    names = [f.name for f in fields(deflated_sharpe.Deflated) if f.name != "periods"]
    return deflated_sharpe.Deflated(**{n: test[f"{against}_{n}"] for n in names})


def _switches_per_year(book: engine.Book) -> float:
    """How often the holding changed after opening."""
    return float((book.turnover.iloc[1:] > 0).sum() / metrics.years(book))


def _trials(run: Run, shared: dict[str, object], family: str, as_of: str) -> list[registry.Trial]:
    first = run.walk.folds[0].decided
    found = []
    for lookback, test in run.walk.variants.items():
        net = run.excess(test.net)
        parameters = {**shared, **run.tag, "lookback_days": int(lookback)}
        early, late, full = (
            metrics.sharpe(x) for x in (net.loc[:first], net.loc[net.index > first], net)
        )
        found.append(
            registry.Trial(
                family, parameters, early, late, full, as_of, metrics.sharpe(run.active(test.net))
            )
        )
    return found


def _variants(run: Run) -> list[dict[str, object]]:
    return [
        {
            **run.tag,
            "lookback_days": int(lookback),
            **asdict(metrics.summarise(test.net, run.benchmark.net, run.risk_free)),
            "switches_per_year": _switches_per_year(test.net),
            "time_invested": 100 * float((test.net.net_exposure > 0.5).mean()),
        }
        for lookback, test in run.walk.variants.items()
    ]


def _folds(run: Run) -> list[dict[str, object]]:
    rows = []
    for fold in run.walk.folds:
        chosen = run.excess(run.walk.variants[fold.chosen].net)
        market = run.excess(run.benchmark.net)
        ours, theirs = run.excess(run.walk.chosen.net), run.excess(run.benchmark_later.net)
        after = ours.index[(ours.index > fold.decided) & (ours.index <= fold.ends)]
        rows.append(
            {
                **run.tag,
                "decided": f"{fold.decided:%Y-%m-%d}",
                "ends": f"{fold.ends:%Y-%m-%d}",
                "lookback_days": int(fold.chosen),
                "training_sharpe": metrics.sharpe(chosen.loc[: fold.decided]),
                "training_benchmark": metrics.sharpe(market.loc[: fold.decided]),
                "test_sharpe": metrics.sharpe(ours.loc[after]),
                "test_benchmark": metrics.sharpe(theirs.loc[after]),
            }
        )
    return rows


def _metrics(run: Run) -> list[dict[str, object]]:
    """In-sample figures average the chosen variant's training windows, one per choice."""
    rows: list[dict[str, object]] = []
    for kind in ("gross", "net"):
        whole = getattr(run.benchmark, kind)
        for title in ("strategy", "benchmark"):
            windows = []
            for fold in run.walk.folds:
                market = _until(whole, fold.decided)
                chosen = _until(getattr(run.walk.variants[fold.chosen], kind), fold.decided)
                book = chosen if title == "strategy" else market
                windows.append(asdict(metrics.summarise(book, market, run.risk_free)))
            average = {key: float(np.mean([w[key] for w in windows])) for key in windows[0]}
            rows.append(
                {**run.tag, "sample": "in-sample", "portfolio": title, "costs": kind, **average}
            )
        later = getattr(run.benchmark_later, kind)
        for title, test in (
            ("strategy", run.walk.chosen),
            ("benchmark", run.benchmark_later),
            ("equal weight", run.equal_weight_later),
        ):
            found = metrics.summarise(getattr(test, kind), later, run.risk_free)
            tag = {**run.tag, "sample": "out-of-sample", "portfolio": title, "costs": kind}
            rows.append({**tag, **asdict(found)})
    return rows


def _periods(run: Run, config: Config) -> list[dict[str, object]]:
    """Separates what choosing a lookback did from what the calendar did. Before costs.

    Rules that are never re-chosen cannot be overfitted by the choice, so any change they show
    between training and testing comes from the periods themselves.
    """
    folds = run.walk.folds
    series = {n: run.excess(b.gross) for n, b in run.walk.variants.items()}
    market = series["benchmark"] = run.excess(run.benchmark.gross)
    tested = run.walk.chosen.gross.returns.index

    def outside_crisis(days: pd.Series) -> pd.Series:
        during = (days.index >= CRISIS[0]) & (days.index <= CRISIS[1])
        kept: pd.Series = days.loc[~during]
        return kept

    # For each line of the table: which series every fold was trained on, and what followed.
    lines: dict[str, list[tuple[list[str], pd.Series]]] = {
        "chosen": [([f.chosen for f in folds], run.excess(run.walk.chosen.gross))],
        "fixed": [([n] * len(folds), series[n].loc[tested]) for n in run.walk.variants],
        "benchmark": [(["benchmark"] * len(folds), market.loc[tested])],
    }
    chosen, fixed = lines["chosen"][0][1], pd.DataFrame({n: x for (n, *_), x in lines["fixed"]})
    lead = bootstrap.lead_over_average(
        chosen.to_numpy(dtype=np.float64),
        fixed.to_numpy(dtype=np.float64),
        metrics.TRADING_DAYS,
        config.validation.resamples,
        config.costs.random_seed,
    )
    lengths = [(len(w), len(outside_crisis(w))) for w in (market.loc[: f.decided] for f in folds)]
    rows = []
    for name, members in lines.items():
        before, calm, after = [], [], []
        for names, later in members:
            windows = [series[n].loc[: f.decided] for n, f in zip(names, folds, strict=True)]
            before.append(np.mean([metrics.sharpe(w) for w in windows]))
            calm.append(np.mean([metrics.sharpe(outside_crisis(w)) for w in windows]))
            after.append(metrics.sharpe(later))
        rows.append(
            {
                **run.tag,
                "series": name,
                "members": len(members),
                "in_sample": float(np.mean(before)),
                "in_sample_calm": float(np.mean(calm)),
                "out_of_sample": float(np.mean(after)),
                "rose": int(np.sum(np.array(after) > np.array(before))),
                "lead_low": lead.low if name == "chosen" else float("nan"),
                "lead_high": lead.high if name == "chosen" else float("nan"),
                "crisis_share": 100 * float(np.mean([1 - kept / n for n, kept in lengths])),
                "windows": len(folds),
                "training_from": f"{market.index[0]:%Y-%m-%d}",
                "tested_from": f"{tested[0]:%Y-%m-%d}",
                "tested_to": f"{tested[-1]:%Y-%m-%d}",
            }
        )
    return rows


def _tests(run: Run, config: Config, counted: registry.Family) -> dict[str, object]:
    """The figures behind the verdict. Everything but the two gross Sharpe ratios is net."""
    marks, book, market = config.validation, run.walk.chosen.net, run.benchmark_later.net
    versus = bootstrap.compare_sharpes(
        book.returns.to_numpy(dtype=np.float64),
        market.returns.to_numpy(dtype=np.float64),
        run.risk_free.loc[book.returns.index].to_numpy(dtype=np.float64),
        metrics.years(book),
        metrics.TRADING_DAYS,
        marks.resamples,
        config.costs.random_seed,
    )
    net = pd.DataFrame({n: run.excess(t.net) for n, t in run.walk.variants.items()})
    split = pbo.estimate(net, marks.cscv_blocks)
    best = str(net.apply(metrics.sharpe).idxmax())
    series: dict[registry.Against, pd.Series] = {
        "cash": net[best],
        "benchmark": run.active(run.walk.variants[best].net),
    }
    deflated = {
        f"{against}_{key}": value
        for against, returns in series.items()
        for key, value in asdict(
            deflated_sharpe.deflate(returns, counted, run.panel, against)
        ).items()
        if key != "periods"
    }
    return {
        **run.tag,
        "out_of_sample_gross": run.sharpe(run.walk.chosen.gross),
        "out_of_sample_net": run.sharpe(book),
        "benchmark_out_of_sample": run.sharpe(market),
        "sharpe_low": versus.sharpe.low,
        "sharpe_high": versus.sharpe.high,
        "cagr": metrics.cagr(book.returns, book.opened),
        "cagr_low": versus.cagr.low,
        "cagr_high": versus.cagr.high,
        "difference": versus.observed,
        "difference_low": versus.difference.low,
        "difference_high": versus.difference.high,
        "p_value": versus.p_value,
        "block_days": versus.block_length,
        "pbo": split.probability,
        "pbo_splits": split.splits,
        "winner_in_sample": split.winner_in_sample,
        "winner_out_of_sample": split.winner_out_of_sample,
        "best_lookback": int(best),
        **deflated,
        "switches_per_year": _switches_per_year(book),
        "turnover": float(book.turnover.sum() / metrics.years(book)),
        "opened": f"{book.opened:%Y-%m-%d}",
        "last": f"{book.returns.index[-1]:%Y-%m-%d}",
    }


def trend_family(
    config: Config, prices: pd.DataFrame, policy_rate: pd.Series, path: Path = registry.PATH
) -> Assessment:
    """Hold XIC above its moving average, otherwise cash, for every lookback in the grid."""
    marks, costs, sectors = config.validation, config.costs, config.sectors
    price, name = prices[sectors.benchmark.ticker].dropna(), marks.trend.family
    as_of = f"{price.index[-1]:%Y-%m-%d}"
    signals = {
        str(n): rules.above_moving_average(price, n) for n in marks.trend.lookback_days.values()
    }
    runs, trials = [], []
    for title in PANELS:
        panel = getattr(sectors.panels, title)
        window = prices.loc[pd.Timestamp(panel.start) :, sectors.panel_tickers(panel)]
        if window.isna().any(axis=None) or any(
            s.index[0] > window.index[0] for s in signals.values()
        ):
            raise DataError(f"The {title} panel lacks prices, or history for the longest average")
        shared: dict[str, object] = {
            "rule": "above_moving_average",
            "asset": sectors.benchmark.ticker,
            "otherwise": "cash",
            "panel_start": panel.start.isoformat(),
            "rebalance": costs.rebalance,
            "transaction_cost_bps": costs.transaction_cost_bps,
            "borrow_cost_annual": costs.borrow_cost_annual,
            "short_rebate_share": costs.short_rebate_share,
        }
        weights = {n: s.loc[window.index] for n, s in signals.items()}
        for timing in TIMINGS:
            run = _run(config, window, policy_rate, weights, title, timing)
            runs.append(run)
            trials += _trials(run, shared, name, as_of)

    # Everything is counted before anything is judged.
    registry.record(trials, path)
    counted = registry.family(name, path)
    measured = pd.DataFrame(row for run in runs for row in _metrics(run))
    training = measured[(measured["sample"] == "in-sample") & (measured["costs"] == "gross")]
    tests = pd.DataFrame(_tests(run, config, counted) for run in runs)
    for column, title in (("in_sample_sharpe", "strategy"), ("benchmark_in_sample", "benchmark")):
        tests[column] = training.loc[training["portfolio"] == title, "sharpe"].to_numpy()
    tests["verdict"] = [verdict(row, marks) for _, row in tests.iterrows()]
    return Assessment(
        tests,
        pd.DataFrame(row for run in runs for row in _folds(run)),
        pd.DataFrame(row for run in runs for row in _variants(run)),
        measured,
        pd.DataFrame(row for run in runs for row in _periods(run, config)),
        {
            "family": name,
            "data_as_of": as_of,
            "computed": dt.date.today().isoformat(),
            "seed": costs.random_seed,
            "resamples": marks.resamples,
            "transaction_bps": costs.transaction_cost_bps,
            "trials": counted.count,
            "input_hash": input_hash({"policy_rate": policy_rate}, prices),
        },
    )


def save(found: Assessment, folder: Path = RESULTS) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in TABLES:
        frame: pd.DataFrame = getattr(found, name)
        frame.to_csv(folder / f"{name}.csv", index=False, float_format="%.4f", lineterminator="\n")
    text = json.dumps(found.meta, indent=2) + "\n"
    (folder / "strategy_meta.json").write_text(text, encoding="utf-8", newline="\n")


def load(folder: Path = RESULTS) -> Assessment:
    if not (folder / "strategy_meta.json").exists():
        raise DataError(
            f"No saved strategy tests in {folder}. Run scripts/run_strategy_tests.py first."
        )
    meta = json.loads((folder / "strategy_meta.json").read_text(encoding="utf-8"))
    frames = {name: pd.read_csv(folder / f"{name}.csv") for name in TABLES}
    return Assessment(**frames, meta=meta)
