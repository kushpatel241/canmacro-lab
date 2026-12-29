"""Run every regime and event measurement on both panels, and save the derived results."""

import datetime as dt
import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from canmacro.config import ROOT, Config, Panel
from canmacro.data import DataError
from canmacro.features import events, regimes, response
from canmacro.features.response import Estimate, Response

RESULTS = ROOT / "data" / "results"
PANELS = ("primary", "secondary")
Key = tuple[str, int, str]  # regime or event id, horizon in months, sector


@dataclass(frozen=True)
class Study:
    """Derived results only: no provider prices or yields."""

    months: pd.DataFrame  # scores and regime at each month-end
    counts: pd.DataFrame  # months per regime and panel
    episodes: pd.DataFrame  # dates of every event
    regime_response: pd.DataFrame
    event_response: pd.DataFrame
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


def run(
    config: Config, macro: Mapping[str, pd.Series], prices: pd.DataFrame, resamples: int
) -> Study:
    specs, sectors, seed = config.series.series, config.sectors, config.costs.random_seed
    benchmark = sectors.benchmark.ticker
    days = pd.DatetimeIndex(prices[benchmark].dropna().index)
    months = regimes.classify(config.regimes, macro, specs, days)
    episodes = {
        e.id: events.detect(e, config.events, macro, specs, days) for e in config.events.events
    }

    by_regime: dict[str, dict[Key, Response]] = {}
    by_event: dict[str, dict[Key, Response]] = {}
    counts = []
    for name in PANELS:
        panel: Panel = getattr(sectors.panels, name)
        start = pd.Timestamp(panel.start)
        tickers = sectors.panel_tickers(panel)
        window = prices.loc[start:, tickers]
        if window.isna().any(axis=None):
            raise DataError(f"The {name} panel has missing prices")

        ends = pd.DatetimeIndex(months.index[months.index >= start])
        returns = response.next_month_returns(window, ends)
        label = months["regime"].reindex(returns.index)
        gaps = {k: returns[k] - returns[benchmark] for k in tickers[1:]}
        sample = pd.DatetimeIndex(returns.index).to_period("M")
        by_regime[name] = {}
        for regime in config.regimes.regimes:
            chosen = returns[label == regime.id]
            counts.append(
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
            for ticker in tickers[1:]:
                if len(chosen):
                    by_regime[name][regime.id, 1, ticker] = response.measure(
                        chosen[ticker],
                        chosen[benchmark],
                        sample,
                        1,
                        response.block_months(gaps[ticker], 1),
                        resamples,
                        seed,
                        len(chosen),
                    )

        by_event[name] = {}
        for event, dates in episodes.items():
            for horizon in config.events.horizons_months:
                known = pd.DatetimeIndex(dates[dates >= window.index[0]])
                after = response.forward_returns(window, known, horizon)
                last = window.index[-1] - pd.DateOffset(months=horizon)
                span = pd.period_range(window.index[0], last, freq="M")
                for ticker in tickers[1:]:
                    if len(after):
                        by_event[name][event, horizon, ticker] = response.measure(
                            after[ticker],
                            after[benchmark],
                            span,
                            horizon,
                            response.block_months(gaps[ticker], horizon),
                            resamples,
                            seed,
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
        "current": {
            "month": f"{months.index[-1]:%Y-%m}",
            "regime": str(months["regime"].iloc[-1]),
            "curve_inverted": bool(months["curve_inverted"].iloc[-1]),
        },
    }
    return Study(
        months.rename_axis("month_end").reset_index(),
        pd.DataFrame(counts),
        pd.DataFrame(listed),
        _table(by_regime),
        _table(by_event),
        meta,
    )


def _regime_on(months: pd.DataFrame, day: pd.Timestamp) -> str:
    """The regime in force on a day: the reading at the latest month-end up to then."""
    earlier = months["regime"].loc[:day]
    return str(earlier.iloc[-1]) if len(earlier) else "before the first regime"


TABLES = ("months", "counts", "episodes", "regime_response", "event_response")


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
    frames = [pd.read_csv(folder / f"{name}.csv") for name in TABLES]
    frames[0]["month_end"] = pd.to_datetime(frames[0]["month_end"])
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    months, counts, episodes, regime_response, event_response = frames
    return Study(months, counts, episodes, regime_response, event_response, meta)
