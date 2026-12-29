"""What the backtest leads one to expect of the live record, fixed before it starts.

The rules for turning a backtest into a prediction are in PREREGISTRATION.md, section 10.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd
from scipy import stats

from canmacro.config import ROOT, ValidationConfig
from canmacro.data import DataError
from canmacro.validation import assessment, bootstrap
from canmacro.validation.metrics import TRADING_DAYS

FOLDER = ROOT / "data" / "results"
SHARES = {"low": 0.025, "middle": 0.5, "high": 0.975}
POWER = 0.8
Prediction = Literal["within noise", "edge", "shortfall"]


@dataclass(frozen=True)
class Expected:
    path: pd.DataFrame  # by trading day: value of 1 invested, and its ratio to XIC's value
    tests: pd.DataFrame  # the verdict and its figures, one row per panel
    metrics: pd.DataFrame  # daily metrics by panel, sample, portfolio and costs
    meta: dict[str, object]
    sharper: dict[str, Any]  # the signal path and the tracking error


def predict(tests: Sequence[pd.Series], marks: ValidationConfig) -> Prediction:
    """An edge needs every test on every panel. Anything unclear is predicted to be noise."""
    if not any(assessment.failures(t, marks) for t in tests):
        return "edge"
    if all(t["difference_high"] < 0 for t in tests):
        return "shortfall"
    return "within noise"


def fan(logs: pd.Series, block: float, days: int, resamples: int, seed: int) -> pd.DataFrame:
    """Quantiles of the growth from daily log returns, by stationary block bootstrap.

    `spread` is the standard deviation of the summed logs, which the time to detect needs.
    """
    values = logs.to_numpy(dtype=np.float64)
    if len(values) < days:
        raise ValueError("the backtest is shorter than the range asked for")
    rng, drawn, size = np.random.default_rng(seed), [], 500  # in batches, to limit memory
    for start in range(0, resamples, size):
        batch = min(size, resamples - start)
        rows = bootstrap.stationary_indices(len(values), block, batch, rng)[:, :days]
        drawn.append(np.cumsum(values[rows], axis=1).astype(np.float32))
    sums = np.concatenate(drawn)
    levels = np.quantile(sums, list(SHARES.values()), axis=0)
    found = pd.DataFrame(np.exp(levels).T, columns=list(SHARES))
    found["spread"] = sums.std(axis=0, ddof=1)
    found.index = pd.RangeIndex(1, days + 1, name="day")
    return found


def own_range(returns: pd.Series, days: int, resamples: int, seed: int) -> pd.DataFrame:
    """The range for the portfolio's own value."""
    block = bootstrap.optimal_block_length(returns.to_numpy(dtype=np.float64))
    return fan(np.log1p(returns), block, days, resamples, seed)


def relative_range(
    gaps: pd.Series, centred: bool, days: int, resamples: int, seed: int
) -> tuple[pd.DataFrame, float]:
    """The range for the portfolio's value divided by XIC's, and the block length used.

    `gaps` are daily differences in log return. Their size comes in clusters, one for each spell
    away from XIC, so the blocks must also be long enough for their squares.
    """
    values = gaps.to_numpy(dtype=np.float64)
    block = max(bootstrap.optimal_block_length(x) for x in (values, values**2))
    used = gaps - gaps.mean() if centred else gaps
    return fan(used, block, days, resamples, seed), block


def years_to_detect(gaps: pd.Series, relative: pd.DataFrame) -> float | None:
    """Years until an edge as large as the backtest's would show with 80% power, two-sided at 5%.

    None if the backtest has no positive edge to look for.
    """
    mean, days = float(gaps.mean()), int(relative.index[-1])
    if mean <= 0:
        return None
    a_day = float(relative["spread"].iloc[-1]) / np.sqrt(days)
    needed = float(stats.norm.ppf(0.975) + stats.norm.ppf(POWER))
    return float((needed * a_day / mean) ** 2 / TRADING_DAYS)


def detectable_gap(relative: pd.DataFrame) -> float:
    """The true yearly lead or shortfall, in percent, that the range would catch 80% of the time."""
    needed = float(stats.norm.ppf(0.975) + stats.norm.ppf(POWER))
    spread, days = float(relative["spread"].iloc[-1]), int(relative.index[-1])
    return float(100 * np.expm1(needed * spread * TRADING_DAYS / days))


def save(found: Expected, folder: Path = FOLDER) -> None:
    found.path.round(6).to_csv(folder / "live_expected.csv", lineterminator="\n")
    found.tests.to_csv(folder / "live_tests.csv", index=False, lineterminator="\n")
    found.metrics.round(4).to_csv(folder / "live_metrics.csv", index=False, lineterminator="\n")
    for name, values in (("expected", found.meta), ("sharper", found.sharper)):
        text = json.dumps(values, indent=2) + "\n"
        (folder / f"live_{name}.json").write_text(text, encoding="utf-8", newline="\n")


def load(folder: Path = FOLDER) -> Expected:
    path = folder / "live_expected.csv"
    if not path.exists():
        raise DataError("no expected range has been saved. Run scripts/prepare_live.py")
    meta = json.loads((folder / "live_expected.json").read_text(encoding="utf-8"))
    tests = pd.read_csv(folder / "live_tests.csv")
    measured = pd.read_csv(folder / "live_metrics.csv")
    sharper = json.loads((folder / "live_sharper.json").read_text(encoding="utf-8"))
    return Expected(pd.read_csv(path, index_col="day"), tests, measured, meta, sharper)
