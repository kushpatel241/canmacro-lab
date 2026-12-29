"""How much history the panel has, and how many economic cycles it contains."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import pandas as pd

from canmacro.config import Recession


@dataclass(frozen=True)
class Window:
    start: pd.Timestamp
    end: pd.Timestamp
    limited_by: str  # the series that starts last
    recessions: int  # whole recessions, peak to trough
    full_cycles: int  # peak to peak, or trough to trough, whichever is more

    @property
    def years(self) -> float:
        return (self.end - self.start).days / 365.25


def window(
    spans: Mapping[str, tuple[pd.Timestamp, pd.Timestamp]], recessions: Sequence[Recession]
) -> Window:
    limited_by = max(spans, key=lambda k: spans[k][0])
    start, end = spans[limited_by][0], min(last for _, last in spans.values())

    def inside(when: object) -> bool:
        return start <= pd.Timestamp(str(when)) <= end

    peaks = sum(inside(r.peak) for r in recessions)
    troughs = sum(inside(r.trough) for r in recessions)
    whole = sum(inside(r.peak) and inside(r.trough) for r in recessions)
    return Window(start, end, limited_by, whole, max(peaks - 1, troughs - 1, 0))
