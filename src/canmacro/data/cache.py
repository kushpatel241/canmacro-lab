"""Parquet cache with a time to live. A missing file is never an error."""

import logging
import os
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd

from canmacro.config import ROOT

log = logging.getLogger(__name__)

CACHE_DIR = ROOT / "data" / "cache"
HOUR = 3600


def count_restated(old: pd.DataFrame, new: pd.DataFrame) -> int:
    """Count past values that differ between two downloads of the same data."""
    rows = old.index.intersection(new.index)
    columns = old.columns.intersection(new.columns)
    before, after = old.loc[rows, columns].to_numpy(), new.loc[rows, columns].to_numpy()
    return int((~np.isclose(before, after, equal_nan=True)).sum())


def get_or_fetch(
    source: str,
    key: str,
    fetch: Callable[[], pd.DataFrame],
    ttl_seconds: int,
    directory: Path = CACHE_DIR,
) -> pd.DataFrame:
    """Return a fresh cached frame, or fetch, compare with the old copy, and store it.

    A failed fetch raises: stale data is never served in its place.
    """
    path = directory / source / f"{key}.parquet"
    old = pd.read_parquet(path) if path.exists() else None
    if old is not None and time.time() - path.stat().st_mtime < ttl_seconds:
        log.info("cache hit %s/%s", source, key)
        return old
    log.info("cache miss %s/%s", source, key)
    new = fetch()
    if old is not None and (changed := count_restated(old, new)):
        log.warning("%s/%s: provider restated %s past value(s)", source, key, changed)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    new.to_parquet(temporary)
    os.replace(temporary, path)
    return new
