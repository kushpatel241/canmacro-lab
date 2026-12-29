"""Run every regime and event measurement on both panels, and save the derived results."""

import datetime as dt
import hashlib
import json
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from canmacro.backtest import references
from canmacro.config import ROOT, Config, Panel
from canmacro.data import DataError
from canmacro.features import events, pooled, regimes, response
from canmacro.features.response import Estimate, Response

RESULTS = ROOT / "data" / "results"
PANELS = ("primary", "secondary")
Key = tuple[str, int, str]  # regime or event id, horizon in months, sector
MAIN, CHECK, NEXT = "2001 baseline", "1986 baseline", "next close"
Cells = dict[str, dict[Key, Response]]  # by panel


@dataclass(frozen=True)
class Study:
    """Derived results only: no provider prices or yields."""

    months: pd.DataFrame  # scores and regime at each month-end
    counts: pd.DataFrame  # months per regime and panel
    episodes: pd.DataFrame  # dates of every event
    regime_response: pd.DataFrame
    event_response: pd.DataFrame
    pooled_effects: pd.DataFrame  # one effect per regime, shared by all sectors
    joint_tests: pd.DataFrame
    robustness: pd.DataFrame  # every result beside the same one under each check
    references: pd.DataFrame  # benchmark and equal-weight portfolio metrics
    calendar_years: pd.DataFrame
    meta: dict[str, object]


def _estimate(name: str, e: Estimate) -> dict[str, float]:
    low, high = (e.interval.low, e.interval.high) if e.interval else (np.nan, np.nan)
    return {name: e.value, f"{name}_low": low, f"{name}_high": high}


def _row(key: Key, panel: str, r: Response, stable: tuple[str, str]) -> dict[str, object]:
    return {
        "id": key[0],
        "horizon_months": key[1],
        "sector": key[2],
        "panel": panel,
        "count": r.count,
        "separate": r.separate,
        **_estimate("excess", r.excess),
        "verdict": r.verdict,
        "stable": stable[0],
        "stable_note": stable[1],
        **_estimate("total", r.total),
        **_estimate("median", r.median),
        **_estimate("deviation", r.deviation),
        "min": r.low,
        "max": r.high,
        **_estimate("hit_rate", r.hit_rate),
        "failure_rate": 100 - r.hit_rate.value,
        "detectable": r.detectable,
        "block_months": r.block_months,
    }


def _table(found: dict[str, dict[Key, Response]]) -> pd.DataFrame:
    keys = list(dict.fromkeys(k for panel in PANELS for k in found[panel]))
    rows = []
    for key in keys:
        stable = response.stability(*(found[panel].get(key) for panel in PANELS))
        rows += [_row(key, p, found[p][key], stable) for p in PANELS if key in found[p]]
    return pd.DataFrame(rows)


def input_hash(macro: Mapping[str, pd.Series], prices: pd.DataFrame) -> str:
    digest = hashlib.sha256()
    columns = {str(c): prices[c] for c in prices} | dict(macro)
    for name in sorted(columns):
        digest.update(name.encode())
        rows = pd.util.hash_pandas_object(columns[name].dropna())
        digest.update(rows.to_numpy().tobytes())
    return digest.hexdigest()[:12]


@dataclass(frozen=True)
class RegimeResults:
    """Everything measured from one regime classification."""

    counts: list[dict[str, object]]
    cells: dict[str, dict[Key, Response]]
    effects: list[dict[str, object]]
    tests: list[dict[str, object]]


def _panel_prices(config: Config, prices: pd.DataFrame, name: str) -> pd.DataFrame:
    """Prices for one panel, benchmark first."""
    panel: Panel = getattr(config.sectors.panels, name)
    window = prices.loc[pd.Timestamp(panel.start) :, config.sectors.panel_tickers(panel)]
    if window.isna().any(axis=None):
        raise DataError(f"The {name} panel has missing prices")
    return window


def measure_regimes(
    config: Config, months: pd.DataFrame, prices: pd.DataFrame, resamples: int, baseline: str
) -> RegimeResults:
    """Sector returns after each regime, cell by cell and pooled, on both panels."""
    seed, results = config.costs.random_seed, RegimeResults([], {}, [], [])
    for name in PANELS:
        window = _panel_prices(config, prices, name)
        benchmark, *tickers = window.columns
        ends = pd.DatetimeIndex(months.index[months.index >= window.index[0]])
        returns = response.next_month_returns(window, ends)
        label = months["regime"].reindex(returns.index)
        excess = returns[tickers].sub(returns[benchmark], axis=0)
        sample = pd.DatetimeIndex(returns.index).to_period("M")
        cells = results.cells.setdefault(name, {})
        for regime in config.regimes.regimes:
            chosen = returns[label == regime.id]
            results.counts.append(
                {
                    "id": regime.id,
                    "panel": name,
                    "months": len(chosen),
                    "share": 100 * len(chosen) / len(returns),
                    "spells": int(((label == regime.id) & (label.shift() != regime.id)).sum()),
                    "first": f"{returns.index[0]:%Y-%m}",
                    "last": f"{returns.index[-1]:%Y-%m}",
                }
            )
            for ticker in tickers:
                if len(chosen):
                    cells[regime.id, 1, ticker] = response.measure(
                        chosen[ticker],
                        chosen[benchmark],
                        sample,
                        1,
                        response.block_months(excess[ticker], 1),
                        resamples,
                        seed,
                        len(chosen),
                    )
        fit = pooled.estimate(excess, label, seed)
        tag = {"baseline": baseline, "panel": name}
        results.effects.extend(tag | asdict(e) | {"verdict": e.verdict} for e in fit.effects)
        results.tests.extend(
            tag | {"test": key} | asdict(test) | {"verdict": test.verdict}
            for key, test in (("same_for_all", fit.same_for_all), ("any_sector", fit.any_sector))
        )
    return results


def measure_events(
    config: Config, episodes: Mapping[str, pd.DatetimeIndex], prices: pd.DataFrame, resamples: int
) -> dict[str, dict[Key, Response]]:
    """Sector returns after each event, on both panels."""
    results: dict[str, dict[Key, Response]] = {}
    for name in PANELS:
        window = _panel_prices(config, prices, name)
        benchmark, *tickers = window.columns
        ends = regimes.complete_month_ends(pd.DatetimeIndex(window.index))
        monthly = response.next_month_returns(window, ends)
        found = results.setdefault(name, {})
        for event, dates in episodes.items():
            for horizon in config.events.horizons_months:
                known = pd.DatetimeIndex(dates[dates >= window.index[0]])
                after = response.forward_returns(window, known, horizon)
                last = window.index[-1] - pd.DateOffset(months=horizon)
                span = pd.period_range(window.index[0], last, freq="M")
                for ticker in tickers:
                    if len(after):
                        found[event, horizon, ticker] = response.measure(
                            after[ticker],
                            after[benchmark],
                            span,
                            horizon,
                            response.block_months(monthly[ticker] - monthly[benchmark], horizon),
                            resamples,
                            config.costs.random_seed,
                        )
    return results


def compare(check: str, kind: str, main: Cells, other: Cells) -> pd.DataFrame:
    """Each main result beside the same one under a check, and whether its conclusion changed."""
    rows = []
    for panel in PANELS:
        ours, theirs = main[panel], other[panel]
        for key in dict.fromkeys([*ours, *theirs]):
            line: dict[str, object] = {
                "check": check,
                "kind": kind,
                "id": key[0],
                "horizon_months": key[1],
                "sector": key[2],
                "panel": panel,
            }
            for name, found in (("main", ours.get(key)), ("check", theirs.get(key))):
                line[f"{name}_count"] = found.count if found else 0
                line |= _estimate(f"{name}_excess", found.excess) if found else {}
                line[f"{name}_verdict"] = found.verdict if found else "no observations"
            line["changed"] = line["main_verdict"] != line["check_verdict"]
            rows.append(line)
    return pd.DataFrame(rows)


def run(
    config: Config, macro: Mapping[str, pd.Series], prices: pd.DataFrame, resamples: int
) -> Study:
    specs, sectors, seed = config.series.series, config.sectors, config.costs.random_seed
    days = pd.DatetimeIndex(prices[sectors.benchmark.ticker].dropna().index)
    months = regimes.classify(config.regimes, macro, specs, days)
    longer = config.regimes.model_copy(
        update={"zscore_start": config.regimes.robustness_zscore_start}
    )
    months_check = regimes.classify(longer, macro, specs, days)
    # The check may only relabel the main study's months, never add any.
    if not months.index.isin(months_check.index).all():
        raise DataError("the baseline check does not cover every month of the main study")
    months_check = months_check.loc[months.index]
    episodes = {
        e.id: events.detect(e, config.events, macro, specs, days) for e in config.events.events
    }
    # The main study earns returns from the signal day's own close. This check waits a day: each
    # date is given the next trading day's price, so windows start and end one day later.
    delayed = prices.shift(-1).iloc[:-1]
    with ThreadPoolExecutor(max_workers=3) as pool:
        by_regime = [
            pool.submit(measure_regimes, config, m, p, resamples, name)
            for m, p, name in (
                (months, prices, MAIN),
                (months_check, prices, CHECK),
                (months, delayed, NEXT),
            )
        ]
        after = [
            pool.submit(measure_events, config, episodes, p, resamples) for p in (prices, delayed)
        ]
        main, check, regimes_next = (f.result() for f in by_regime)
        by_event, events_next = (f.result() for f in after)
    robustness = pd.concat(
        [
            compare(CHECK, "regime", main.cells, check.cells),
            compare(NEXT, "regime", main.cells, regimes_next.cells),
            compare(NEXT, "event", by_event, events_next),
        ],
        ignore_index=True,
    )
    portfolios, calendar_years = references.run(
        config, prices, macro[config.costs.risk_free_series]
    )

    listed = [
        {"id": k, "date": d.date(), "regime": _regime_on(months, d)}
        for k, dates in episodes.items()
        for d in dates
    ]
    meta: dict[str, object] = {
        "data_as_of": f"{days[-1]:%Y-%m-%d}",
        "computed": dt.date.today().isoformat(),
        "seed": seed,
        "resamples": resamples,
        "input_hash": input_hash(macro, prices[sectors.panel_tickers(sectors.panels.secondary)]),
        "transitions_per_year": {
            p: round(
                regimes.transitions_per_year(
                    months["regime"].loc[pd.Timestamp(getattr(sectors.panels, p).start) :]
                ),
                2,
            )
            for p in PANELS
        },
        "baseline_check": {
            p: {
                "months_moved": int(
                    (months["regime"] != months_check["regime"])
                    .loc[pd.Timestamp(getattr(sectors.panels, p).start) :]
                    .sum()
                ),
                "months": len(months.loc[pd.Timestamp(getattr(sectors.panels, p).start) :]),
            }
            for p in PANELS
        },
        "costs": {
            "transaction_bps": config.costs.transaction_cost_bps,
            "borrow_percent": 100 * config.costs.borrow_cost_annual,
            "short_rebate_percent": 100 * config.costs.short_rebate_share,
        },
        "current": {
            "month": f"{months.index[-1]:%Y-%m}",
            "regime": str(months["regime"].iloc[-1]),
            "curve_inverted": bool(months["curve_inverted"].iloc[-1]),
        },
    }
    return Study(
        months.rename_axis("month_end").reset_index(),
        pd.DataFrame(main.counts),
        pd.DataFrame(listed),
        _table(main.cells),
        _table(by_event),
        pd.DataFrame(main.effects + check.effects + regimes_next.effects),
        pd.DataFrame(main.tests + check.tests + regimes_next.tests),
        robustness,
        portfolios,
        calendar_years,
        meta,
    )


def _regime_on(months: pd.DataFrame, day: pd.Timestamp) -> str:
    """The regime in force on a day: the reading at the latest month-end up to then."""
    earlier = months["regime"].loc[:day]
    return str(earlier.iloc[-1]) if len(earlier) else "before the first regime"


TABLES = (
    "months",
    "counts",
    "episodes",
    "regime_response",
    "event_response",
    "pooled_effects",
    "joint_tests",
    "robustness",
    "references",
    "calendar_years",
)


def save(study: Study, folder: Path = RESULTS) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in TABLES:
        frame: pd.DataFrame = getattr(study, name)
        frame.to_csv(folder / f"{name}.csv", index=False, float_format="%.4f", lineterminator="\n")
    text = json.dumps(study.meta, indent=2) + "\n"
    (folder / "meta.json").write_text(text, encoding="utf-8", newline="\n")


def load(folder: Path = RESULTS) -> Study:
    if not (folder / "meta.json").exists():
        raise DataError(f"No saved results in {folder}. Run scripts/run_study.py first.")
    frames = {name: pd.read_csv(folder / f"{name}.csv") for name in TABLES}
    frames["months"]["month_end"] = pd.to_datetime(frames["months"]["month_end"])
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    return Study(**frames, meta=meta)
