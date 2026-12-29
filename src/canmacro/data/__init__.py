"""Data clients, cache, vintages and calendar alignment."""

from dataclasses import dataclass


class DataError(RuntimeError):
    """The provider returned something this project cannot safely use."""


@dataclass(frozen=True)
class Description:
    """What the provider itself says a series is."""

    label: str
    unit: str
    frequency: str
