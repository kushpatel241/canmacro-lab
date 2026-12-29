"""Append-only archive of provider files whose history is restated.

Each download is saved unmodified as `<directory>/YYYY-MM-DD.<ext>` and committed to git.
Live signals must read the vintage that existed on the signal date, through `as_of`.
"""

import logging
from datetime import date
from pathlib import Path

from canmacro.config import ROOT
from canmacro.data import DataError

log = logging.getLogger(__name__)

VINTAGE_ROOT = ROOT / "data" / "vintages"


def _all(directory: Path) -> dict[date, Path]:
    return {date.fromisoformat(p.stem): p for p in sorted(directory.glob("????-??-??.*"))}


def archive(content: bytes, on: date, directory: Path, suffix: str) -> Path:
    """Save `content` verbatim as the vintage for `on`, unless the newest one is identical."""
    existing = _all(directory)
    if existing:
        newest = max(existing)
        if existing[newest].read_bytes() == content:
            log.info("%s vintage %s is still current", directory.name, newest)
            return existing[newest]
        if on <= newest:
            raise DataError(f"Refusing to add {directory.name} vintage {on}: {newest} differs")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{on.isoformat()}.{suffix}"
    path.write_bytes(content)
    log.info("Archived %s vintage %s", directory.name, on)
    return path


def as_of(when: date, directory: Path) -> Path:
    """Return the newest vintage archived on or before `when`; never a later one."""
    available = {on: path for on, path in _all(directory).items() if on <= when}
    if not available:
        raise DataError(f"No {directory.name} vintage was archived on or before {when}")
    return available[max(available)]
