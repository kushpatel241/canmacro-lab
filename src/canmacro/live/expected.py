"""The range the backtest leads one to expect for the live record, fixed before it starts."""

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from canmacro.config import ROOT
from canmacro.data import DataError
from canmacro.validation import bootstrap

FOLDER = ROOT / "data" / "results"
SHARES = {"low": 0.025, "middle": 0.5, "high": 0.975}


@dataclass(frozen=True)
class Expected:
    path: pd.DataFrame  # value of 1 invested, by number of trading days
    meta: dict[str, object]


def fan(returns: pd.Series, days: int, resamples: int, seed: int) -> pd.DataFrame:
    """Quantiles of the value of 1 after each number of days, by stationary block bootstrap."""
    values = np.log1p(returns.to_numpy(dtype=np.float64))
    if len(values) < days:
        raise ValueError("the backtest is shorter than the range asked for")
    block = bootstrap.optimal_block_length(returns.to_numpy(dtype=np.float64))
    rng, drawn, size = np.random.default_rng(seed), [], 500  # in batches, to limit memory
    for start in range(0, resamples, size):
        batch = min(size, resamples - start)
        rows = bootstrap.stationary_indices(len(values), block, batch, rng)[:, :days]
        drawn.append(np.cumsum(values[rows], axis=1).astype(np.float32))
    levels = np.quantile(np.concatenate(drawn), list(SHARES.values()), axis=0)
    found = pd.DataFrame(np.exp(levels).T, columns=list(SHARES))
    found.index = pd.RangeIndex(1, days + 1, name="day")
    return found


def save(found: Expected, folder: Path = FOLDER) -> None:
    found.path.round(6).to_csv(folder / "live_expected.csv", lineterminator="\n")
    text = json.dumps(found.meta, indent=2) + "\n"
    (folder / "live_expected.json").write_text(text, encoding="utf-8", newline="\n")


def load(folder: Path = FOLDER) -> Expected:
    path = folder / "live_expected.csv"
    if not path.exists():
        raise DataError("no expected range has been saved. Run scripts/prepare_live.py")
    meta = json.loads((folder / "live_expected.json").read_text(encoding="utf-8"))
    return Expected(pd.read_csv(path, index_col="day"), meta)
