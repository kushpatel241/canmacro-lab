"""One entry point for every macro series, whatever its provider."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from canmacro.config import SeriesSpec
from canmacro.data import (
    Description,
    boc,
    cache,
    eia,
    frb,
    splice,
    statcan,
    treasury,
    vintages,
)

log = logging.getLogger(__name__)

TTL_SECONDS = 12 * cache.HOUR


@dataclass(frozen=True)
class VintageSource:
    download: Callable[[str], bytes]
    parse: Callable[[bytes, str], pd.Series]
    suffix: str


DESCRIBE: dict[str, Callable[[str], Description]] = {
    "boc": boc.describe,
    "statcan": statcan.describe,
    "treasury": treasury.describe,
    "eia": eia.describe,
    "frb": frb.describe,
}
OBSERVATIONS: dict[str, Callable[[str], pd.Series]] = {
    "boc": boc.observations,
    "statcan": statcan.observations,
    "treasury": treasury.observations,
    "eia": eia.observations,
}
VINTAGE_SOURCES: dict[str, VintageSource] = {
    "statcan": VintageSource(statcan.download, statcan.parse, "json"),
    "frb": VintageSource(frb.download, frb.parse, "csv"),
}


def refresh_vintage(spec: SeriesSpec, on: date, root: Path = vintages.VINTAGE_ROOT) -> Path:
    """Download a restated series and archive it. The file is parsed first, so a bad one
    is never saved."""
    assert spec.vintage_dir is not None
    source = VINTAGE_SOURCES[spec.provider]
    content = source.download(spec.candidate_id)
    source.parse(content, spec.candidate_id)
    return vintages.archive(content, on, root / spec.vintage_dir, source.suffix)


def _cached(name: str, provider: str, series_id: str) -> pd.Series:
    key = f"{name}_{series_id}".replace(" ", "")
    frame = cache.get_or_fetch(
        provider,
        key,
        lambda: OBSERVATIONS[provider](series_id).to_frame("value"),
        TTL_SECONDS,
    )
    return frame["value"].rename(name)


def load_older(name: str, spec: SeriesSpec) -> pd.Series:
    """Load the series that supplies the values before `spec.history.join_date`."""
    assert spec.history is not None
    older = _cached(name, spec.history.provider, spec.history.series_id)
    return splice.clean(older, spec.history.zero_means_missing)


def load_newer(name: str, spec: SeriesSpec) -> pd.Series:
    """Load the current series alone, without its older history."""
    return _cached(name, spec.provider, spec.candidate_id)


def load(
    name: str,
    spec: SeriesSpec,
    as_of: date,
    *,
    unverified: bool = False,
    root: Path = vintages.VINTAGE_ROOT,
) -> pd.Series:
    """Load a series as it could be known on `as_of`.

    Only the verification script may pass `unverified=True`, which uses the candidate ID.
    """
    series_id = spec.candidate_id if unverified else spec.require_id()
    if spec.revises_retroactively:
        assert spec.vintage_dir is not None
        path = vintages.as_of(as_of, root / spec.vintage_dir)
        log.warning(
            "%s revises retroactively: vintage %s is not point-in-time history", name, path.stem
        )
        series = VINTAGE_SOURCES[spec.provider].parse(path.read_bytes(), series_id)
    else:
        if spec.revision_source is None:
            log.warning("%s: no revision policy found from %s", name, spec.provider)
        series = _cached(name, spec.provider, series_id)
        if spec.history is not None:
            series = splice.join(load_older(name, spec), series, spec.history)
    return series.loc[: pd.Timestamp(as_of)].rename(name)
