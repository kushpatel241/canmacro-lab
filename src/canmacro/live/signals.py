"""The daily signal: what the live rule wants, given only what was known at today's close.

A signal can only be made on its own day, after the close, and is never rewritten. Only the GitHub
Actions job saves one. Its commit, and the run record on GitHub, show when it was made.
"""

import datetime as dt
import hashlib
import json
import os
from collections.abc import Mapping
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from canmacro.backtest import strategy as design
from canmacro.backtest.strategy import Signals, Strategy
from canmacro.config import ROOT, Config
from canmacro.data import DataError
from canmacro.features import events, regimes
from canmacro.validation import lab, registry

FOLDER = ROOT / "live" / "signals"
TORONTO = ZoneInfo("America/Toronto")
CLOSE = dt.time(16, 15)  # the closing auction is over
NOTE = "Research experiment. Not investment advice and not a recommendation."


class NoTradingToday(Exception):
    """There is no price for today: a holiday, or the provider is late."""


def chosen(config: Config) -> Strategy:
    if config.live.strategy is None:
        raise DataError(
            "No live rule has been chosen. Register one with scripts/register_strategies.py, then "
            "copy it into config/live.yaml"
        )
    found = Strategy.model_validate(config.live.strategy)
    if found.basis != "daily":
        raise DataError("The live rule must be a daily one, because its record is daily")
    return found


def identity(strategy: Strategy) -> str:
    """The same short hash that data/lab_strategies.md files the rule under."""
    return hashlib.sha256(strategy.model_dump_json().encode()).hexdigest()[:12]


def require_registered(strategy: Strategy, config: Config, path: Path = registry.PATH) -> None:
    """Refuse a rule whose trials are not on record, on any panel it can run on."""
    known = set(registry.read(path)["config_hash"])
    for name in ("primary", "secondary"):
        if not lab.available(strategy, name, config):
            continue
        panel = getattr(config.sectors.panels, name)
        parameters = lab.parameters(
            strategy, strategy.hold_months, name, panel, "next_close", config
        )
        trial = registry.Trial(config.validation.lab.family, parameters, 0, 0, 0, "", 0)
        if trial.config_hash not in known:
            raise DataError(
                "The live rule is not in the trial registry. Run scripts/register_strategies.py"
            )


def fingerprint(series: pd.Series) -> dict[str, object]:
    """Identifies a series without publishing its values, which some sources do not allow.

    The hash is of plain text, one `date,value` line per observation, so that anyone holding the
    same data can check it with any tool.
    """
    known = series.dropna()
    days = pd.DatetimeIndex(known.index)
    lines = "".join(f"{d:%Y-%m-%d},{float(v)!r}\n" for d, v in zip(days, known, strict=True))
    return {
        "last_observation": f"{days[-1]:%Y-%m-%d}",
        "observations": len(known),
        "sha256": hashlib.sha256(lines.encode()).hexdigest(),
    }


def build(
    strategy: Strategy,
    config: Config,
    macro: Mapping[str, pd.Series],
    prices: pd.DataFrame,
    now: dt.datetime,
) -> dict[str, object]:
    """Today's signal. Raises unless today's closing prices are in and the market has closed."""
    local, benchmark = now.astimezone(TORONTO), config.sectors.benchmark.ticker
    today = pd.Timestamp(local.date())
    open_days = pd.DatetimeIndex(prices[benchmark].dropna().index)
    prices = prices.reindex(open_days).loc[:today]
    macro = {name: series.loc[:today] for name, series in macro.items()}
    days = pd.DatetimeIndex(prices.index)
    if days[-1] != today:
        raise NoTradingToday(f"the newest {benchmark} price is from {days[-1]:%Y-%m-%d}")
    if local.time() < CLOSE:
        raise DataError(f"It is {local:%H:%M} in Toronto, so today's close is not known yet")
    used = prices[[benchmark, *strategy.slots]]
    if missing := [str(c) for c in used if pd.isna(used[c].loc[today])]:
        raise DataError(f"No price today for {missing}")

    # The same code as the study, so the live rule cannot drift away from what was tested.
    specs = config.series.series
    months = regimes.classify(config.regimes, macro, specs, days)
    episodes = pd.DataFrame({"id": [], "date": pd.DatetimeIndex([])})
    if strategy.trigger == "event":
        rule = next(e for e in config.events.events if e.id == strategy.setting)
        found = events.detect(rule, config.events, macro, specs, days)
        episodes = pd.DataFrame({"id": rule.id, "date": pd.DatetimeIndex(found)})
    signals = Signals(used, months["regime"], episodes)
    on = design.triggered(strategy, signals, config.validation.lab.rsi_days)
    latest = regimes.complete_month_ends(days)[-1]
    if on.index[-1] != latest or months.index[-1] != latest:
        raise DataError(f"The rule cannot be read at the last month-end, {latest:%Y-%m-%d}")
    wanted = design.targets(strategy, on, strategy.hold_months, days, benchmark).iloc[-1]

    names = macro | {str(c): used[c] for c in used}
    data = {name: fingerprint(series) for name, series in sorted(names.items())}
    month = months.iloc[-1]
    return {
        "date": f"{today:%Y-%m-%d}",
        "generated_at": now.astimezone(dt.UTC).isoformat(timespec="seconds"),
        "note": NOTE,
        "strategy": {"id": identity(strategy), "rule": strategy.model_dump()},
        "regime": {
            "id": str(month["regime"]),
            "label": next(r.label for r in config.regimes.regimes if r.id == month["regime"]),
            "read_at": f"{latest:%Y-%m-%d}",
            "growth_score": round(float(month["growth"]), 4),
            "inflation_score": round(float(month["inflation"]), 4),
        },
        "trigger_on": {str(t): bool(v) for t, v in on.iloc[-1].items()},
        "target_weights": {str(t): round(float(w), 6) for t, w in wanted.items()},
        "execution": "traded at the close of the first trading day of a month, using the "
        "signal of the trading day before",
        "data": data,
        "input_sha256": hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest(),
        "code_version": os.environ.get("GITHUB_SHA"),
        "run_id": os.environ.get("GITHUB_RUN_ID"),
    }


def require_actions() -> None:
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise DataError(
            "Only the GitHub Actions job may write to live/, because its run record is what shows "
            "when a signal was made. Use --preview to see a signal without saving it there."
        )


def save(signal: Mapping[str, object], folder: Path = FOLDER) -> Path:
    path = folder / f"{signal['date']}.json"
    if path.exists():
        raise DataError(f"{path.name} already exists, and a signal is never rewritten")
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(signal, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


def read(folder: Path = FOLDER) -> list[dict[str, object]]:
    """Every saved signal, oldest first. Raises if they do not all follow one rule."""
    found: list[dict[str, object]] = []
    for path in sorted(folder.glob("????-??-??.json")):
        signal = json.loads(path.read_text(encoding="utf-8"))
        if signal["date"] != path.stem:
            raise DataError(f"{path.name} says it is for {signal['date']}")
        if found and signal["strategy"] != found[0]["strategy"]:
            raise DataError(f"{path.name} follows another rule than the first signal")
        found.append(signal)
    return found


def weights(found: list[dict[str, object]]) -> pd.DataFrame:
    """Target weights by signal date."""
    rows = [pd.Series(s["target_weights"], dtype=float) for s in found]
    return pd.DataFrame(rows, index=pd.DatetimeIndex([str(s["date"]) for s in found]))
