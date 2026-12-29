"""Append-only trial registry (brief A6).

The Deflated Sharpe Ratio is only as honest as its count of trials. Every configuration that is
ever evaluated adds one row here, and the count is read from here and nowhere else. A repeated
configuration is not a new trial. There is no way to remove a row, and tests/test_validation.py
checks every committed version of the file against the one before it.

Only scripts write here, and the result is committed. The app never does: its host discards files
on restart, so trials saved there would vanish and the count would silently fall.
"""

import hashlib
import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import pandas as pd
from streamlit import runtime

from canmacro.config import ROOT
from canmacro.data import DataError

PATH = ROOT / "data" / "trials.parquet"
Against = Literal["cash", "benchmark"]
MEASURES: dict[Against, str] = {
    "cash": "full_sample_sharpe",
    "benchmark": "full_sample_active_sharpe",
}
COLUMNS = {
    "timestamp": "datetime64[us, UTC]",
    "family": "str",
    "config_hash": "str",
    "parameters": "str",  # JSON
    "in_sample_sharpe": "float64",  # first 60 months, net, annualized
    "out_of_sample_sharpe": "float64",  # every later month
    "full_sample_sharpe": "float64",  # both together: the one a choice is made on
    "data_as_of": "str",
    "full_sample_active_sharpe": "float64",  # of the return above the benchmark's
}


@dataclass(frozen=True)
class Trial:
    family: str
    parameters: dict[str, object]  # everything that defines the configuration, sample included
    in_sample_sharpe: float
    out_of_sample_sharpe: float
    full_sample_sharpe: float
    data_as_of: str
    full_sample_active_sharpe: float

    @property
    def config_hash(self) -> str:
        text = json.dumps([self.family, self.parameters], sort_keys=True)
        return hashlib.sha256(text.encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Family:
    """Every trial of one strategy family. Build it with `family`, never by hand."""

    name: str
    rows: pd.DataFrame

    @property
    def count(self) -> int:
        return len(self.rows)

    def sharpes(self, panel: str, against: Against) -> pd.Series:
        """Full-sample Sharpe ratios, above cash or above the benchmark, on one panel."""
        panels = self.rows["parameters"].map(lambda text: json.loads(text)["panel"])
        found: pd.Series = self.rows.loc[panels == panel, MEASURES[against]]
        return found


def read(path: Path = PATH) -> pd.DataFrame:
    if not path.exists():
        raise DataError(
            f"{path} is missing. It is the permanent record of every trial, so it is never "
            "recreated empty. Restore it from git."
        )
    rows = pd.read_parquet(path)
    if list(rows.columns) != list(COLUMNS):
        raise DataError(f"{path} has unexpected columns: {list(rows.columns)}")
    return rows


def check_extends(before: pd.DataFrame, after: pd.DataFrame) -> None:
    """Raise unless `after` starts with every row of `before`, unchanged and in order."""
    shared = list(before.columns)
    kept = after[shared].iloc[: len(before)].reset_index(drop=True)
    if len(after) < len(before) or not kept.equals(before.reset_index(drop=True)):
        raise DataError("The trial registry is append-only, but earlier rows were changed")


def record(trials: Sequence[Trial], path: Path = PATH) -> int:
    """Append configurations never seen before. Returns how many were new."""
    if runtime.exists():
        raise DataError(
            "The app may not write to the trial registry. Run a script and commit the result."
        )
    before = read(path)
    known = set(before["config_hash"])
    fresh = {t.config_hash: t for t in trials if t.config_hash not in known}
    if not fresh:
        return 0
    now = pd.Timestamp.now(tz="UTC")
    added = pd.DataFrame(
        {
            "timestamp": now,
            "family": t.family,
            "config_hash": key,
            "parameters": json.dumps(t.parameters, sort_keys=True),
            "in_sample_sharpe": t.in_sample_sharpe,
            "out_of_sample_sharpe": t.out_of_sample_sharpe,
            "full_sample_sharpe": t.full_sample_sharpe,
            "data_as_of": t.data_as_of,
            "full_sample_active_sharpe": t.full_sample_active_sharpe,
        }
        for key, t in fresh.items()
    ).astype(COLUMNS)
    after = pd.concat([before, added], ignore_index=True) if len(before) else added
    check_extends(before, after)
    # Written beside the original and then swapped in, so a crash cannot leave half a file.
    partial = path.with_suffix(".partial")
    after.to_parquet(partial, index=False)
    os.replace(partial, path)
    return len(fresh)


def everything(path: Path = PATH) -> Family:
    """Every trial of every family, for strategies with no trials of their own on record."""
    return Family("all registered trials", read(path))


def family(name: str, path: Path = PATH) -> Family:
    rows = read(path)
    return Family(name, rows[rows["family"] == name].reset_index(drop=True))
