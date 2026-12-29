"""The saved series that strategies built in the app are run on.

The app must never fetch data, so this module only reads and writes files. Downloading belongs to
scripts/export_lab_series.py. There are two versions. The daily one stays on the owner's computer.
The monthly one is committed, and DATA_TERMS.md explains why only that one may be.

Daily prices are stored as daily total returns: rebuilt from 1, they give the same signals and
results, because every rule here depends only on relative prices.
"""

import json
import os
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from canmacro.backtest import references
from canmacro.backtest.strategy import MonthlySignals, Signals
from canmacro.config import ROOT, Config
from canmacro.data import DataError
from canmacro.features import study
from canmacro.features.regimes import complete_month_ends

FOLDER = ROOT / "data" / "lab"
RATE = "policy_rate"
PUBLISHED = ROOT / "data" / "monthly"


@dataclass(frozen=True)
class Market:
    signals: Signals
    policy_rate: pd.Series
    as_of: str
    input_hash: str  # of the prices the returns were computed from


@dataclass(frozen=True)
class Monthly:
    """One row per month: a signal at its last close, traded at the next day's close."""

    signals: MonthlySignals  # by month-end
    returns: pd.DataFrame  # by trade day, since the trade day before
    cash: pd.Series
    as_of: str  # the last trade day
    input_hash: str


def to_monthly(data: Market, config: Config) -> Monthly:
    """Reduce daily prices to what may be published. No price level is kept."""
    prices, marks = data.signals.prices, config.validation.lab
    days = pd.DatetimeIndex(prices.index)
    ends = complete_month_ends(days)
    ends = ends[ends < days[-1]]  # the last signal needs a later day to trade on
    traded = days[days.get_indexer(ends) + 1]
    closes = prices.loc[ends]
    average = closes.rolling(marks.average_months).mean()
    above = (closes > average).astype(float).where(average.notna())
    past = closes.iloc[:, 1:].shift(1) / closes.iloc[:, 1:].shift(12) - 1
    ranks = past.rank(axis=1, ascending=False, method="first")
    interest = (1 + references.risk_free(config, data.policy_rate, days).fillna(0.0)).cumprod()
    returns = prices.loc[traded].pct_change(fill_method=None).round(6)
    cash = interest.loc[traded].pct_change().round(8)
    # Nothing is published that no panel uses. Earlier signals are needed by long holding periods.
    first = int(ends.searchsorted(pd.Timestamp(config.sectors.panels.primary.start)))
    returns.iloc[: first + 1], cash.iloc[: first + 1] = float("nan"), float("nan")
    start = max(first - max(marks.hold_months) + 1, 0)
    return Monthly(
        MonthlySignals(
            above.iloc[start:],
            ranks.iloc[start:],
            data.signals.regimes,
            data.signals.episodes,
            marks.average_months,
        ),
        returns.iloc[start:],
        cash.iloc[start:],
        f"{traded[-1]:%Y-%m-%d}",
        data.input_hash,
    )


def save_monthly(data: Monthly, folder: Path = PUBLISHED) -> None:
    signals = data.signals
    table = pd.concat(
        [
            data.returns.add_suffix(" return").set_index(signals.above.index),
            data.cash.rename("cash return").set_axis(signals.above.index),
            signals.above.add_suffix(" above average").astype("Int64"),
            signals.ranks.add_suffix(" momentum rank").astype("Int64"),
        ],
        axis=1,
    )
    table.insert(0, "traded", data.returns.index)
    folder.mkdir(parents=True, exist_ok=True)
    table.to_csv(folder / "returns.csv", index_label="month_end", lineterminator="\n")
    meta = {
        "data_as_of": study.load().meta["data_as_of"],
        "last_trade": data.as_of,
        "average_months": signals.average_months,
        "input_hash": data.input_hash,
    }
    text = json.dumps(meta, indent=2) + "\n"
    (folder / "meta.json").write_text(text, encoding="utf-8", newline="\n")


def load_monthly(folder: Path = PUBLISHED) -> Monthly:
    saved = study.load()
    table = pd.read_csv(folder / "returns.csv", parse_dates=["month_end", "traded"])
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    _same_date(str(meta["data_as_of"]), saved)
    ends, traded = pd.DatetimeIndex(table["month_end"]), pd.DatetimeIndex(table["traded"])

    def part(suffix: str, index: pd.DatetimeIndex) -> pd.DataFrame:
        found = table[[c for c in table if str(c).endswith(suffix)]].astype(float)
        return found.rename(columns=lambda c: str(c).removesuffix(suffix)).set_index(index)

    returns = part(" return", traded)
    regimes, episodes = _macro(saved)
    return Monthly(
        MonthlySignals(
            part(" above average", ends),
            part(" momentum rank", ends),
            regimes,
            episodes,
            int(meta["average_months"]),
        ),
        returns.drop(columns="cash"),
        returns["cash"],
        str(meta["last_trade"]),
        str(meta["input_hash"]),
    )


def read() -> Market | Monthly:
    """The daily version where it exists, and the published monthly one everywhere else."""
    return load() if (FOLDER / "returns.parquet").exists() else load_monthly()


def _macro(saved: study.Study) -> tuple[pd.Series, pd.DataFrame]:
    months, episodes = saved.months, saved.episodes
    regimes = pd.Series(
        months["regime"].to_numpy(), index=pd.DatetimeIndex(pd.to_datetime(months["month_end"]))
    )
    return regimes, episodes.assign(date=pd.to_datetime(episodes["date"]))


def _same_date(as_of: str, saved: study.Study) -> None:
    if as_of != saved.meta["data_as_of"]:
        raise DataError(
            f"the return series ends on {as_of} but the saved study ends on "
            f"{saved.meta['data_as_of']}. Run scripts/export_lab_series.py"
        )


def build(
    saved: study.Study, prices: pd.DataFrame, policy_rate: pd.Series, input_hash: str | None = None
) -> Market:
    """Combine prices with the saved regimes and events, on the benchmark's trading days."""
    regimes, dated = _macro(saved)
    return Market(
        Signals(prices, regimes, dated),
        policy_rate,
        f"{prices.index[-1]:%Y-%m-%d}",
        input_hash or study.input_hash({"policy_rate": policy_rate}, prices),
    )


def save(data: Market, folder: Path = FOLDER) -> None:
    """Write daily returns and the policy rate. No price level is stored."""
    prices = data.signals.prices
    returns = prices.pct_change(fill_method=None)
    if (prices.isna() & prices.ffill().notna()).any(axis=None):
        raise DataError("A price is missing after a fund's first day, so returns would skip a day")
    days = pd.DatetimeIndex(prices.index)
    rate = data.policy_rate.sort_index().reindex(days, method="ffill")
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / "returns.partial"
    returns.assign(**{RATE: rate}).to_parquet(partial)
    os.replace(partial, folder / "returns.parquet")
    meta = {"data_as_of": data.as_of, "input_hash": data.input_hash}
    text = json.dumps(meta, indent=2) + "\n"
    (folder / "meta.json").write_text(text, encoding="utf-8", newline="\n")


def load(folder: Path = FOLDER) -> Market:
    """Read the saved series. Raises if this copy of the project does not include them."""
    path, saved = folder / "returns.parquet", study.load()
    if not path.exists():
        raise DataError("this copy of the project does not include the daily return series")
    frame = pd.read_parquet(path)
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    _same_date(str(meta["data_as_of"]), saved)
    returns = frame.drop(columns=RATE)
    # A fund starts at 1 on the day before its first return.
    started = returns.bfill(limit=1).notna()
    prices = (1 + returns.fillna(0.0)).cumprod().where(started)
    return build(saved, prices, frame[RATE], str(meta["input_hash"]))
