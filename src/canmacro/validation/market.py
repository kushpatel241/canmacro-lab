"""The saved series that strategies built in the app are run on.

The app must never fetch data, so this module only reads and writes files. Downloading belongs to
scripts/export_lab_series.py. Prices are stored as daily total returns: rebuilt from 1, they give
the same signals and results, because every rule here depends only on relative prices.
"""

import json
import os
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from canmacro.backtest.strategy import Signals
from canmacro.config import ROOT
from canmacro.data import DataError
from canmacro.features import study

FOLDER = ROOT / "data" / "lab"
RATE = "policy_rate"


@dataclass(frozen=True)
class Market:
    signals: Signals
    policy_rate: pd.Series
    as_of: str
    input_hash: str  # of the prices the returns were computed from


def build(
    saved: study.Study, prices: pd.DataFrame, policy_rate: pd.Series, input_hash: str | None = None
) -> Market:
    """Combine prices with the saved regimes and events, on the benchmark's trading days."""
    months, episodes = saved.months, saved.episodes
    regimes = pd.Series(
        months["regime"].to_numpy(), index=pd.DatetimeIndex(pd.to_datetime(months["month_end"]))
    )
    dated = episodes.assign(date=pd.to_datetime(episodes["date"]))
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
    if meta["data_as_of"] != saved.meta["data_as_of"]:
        raise DataError(
            f"the return series ends on {meta['data_as_of']} but the saved study ends on "
            f"{saved.meta['data_as_of']}. Run scripts/export_lab_series.py"
        )
    returns = frame.drop(columns=RATE)
    # A fund starts at 1 on the day before its first return.
    started = returns.bfill(limit=1).notna()
    prices = (1 + returns.fillna(0.0)).cumprod().where(started)
    return build(saved, prices, frame[RATE], str(meta["input_hash"]))
