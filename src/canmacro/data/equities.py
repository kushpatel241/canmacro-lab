"""ETF prices behind a provider interface, so the source can be swapped.

Analysis code calls `load_prices`, which returns total-return prices with the documented
corrections applied. To change source, write one class with the same method and register it.
"""

import hashlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Protocol, Self

import numpy as np
import pandas as pd
import yfinance as yf

from canmacro.config import Correction
from canmacro.data import DataError, cache, http, terms

log = logging.getLogger(__name__)

# The TSX quotes in whole cents. A price that was never adjusted for a split sits on this
# grid, and one that was adjusted sits on it only after the adjustment is undone.
GRID_TOLERANCE_CENTS = 0.02
GRID_SHARE = 0.98


@dataclass(frozen=True)
class PriceHistory:
    """Daily frames with one column per ticker."""

    total_return: pd.DataFrame  # adjusted for splits and distributions
    close: pd.DataFrame  # as the provider reports it, adjusted for splits only
    splits: pd.DataFrame  # factor on the day, 0 when there is none
    distributions: pd.DataFrame

    def to_frame(self) -> pd.DataFrame:
        parts = [frame.add_prefix(f"{name} ") for name, frame in vars(self).items()]
        whole: pd.DataFrame = pd.concat(parts, axis=1)
        return whole

    @classmethod
    def from_frame(cls, frame: pd.DataFrame) -> Self:
        def part(name: str) -> pd.DataFrame:
            columns = [str(c) for c in frame if str(c).startswith(f"{name} ")]
            return frame[columns].rename(columns=lambda c: str(c).removeprefix(f"{name} "))

        return cls(*(part(name) for name in cls.__dataclass_fields__))


@dataclass(frozen=True)
class Adjustment:
    """A split the provider reports. `applied` is None when prices cannot settle it."""

    ticker: str
    date: pd.Timestamp
    factor: float
    applied: bool | None


class PriceProvider(Protocol):
    name: str

    def history(self, tickers: Sequence[str]) -> PriceHistory: ...


class YahooPrices:
    """yfinance: an unofficial client. Yahoo's terms restrict automated access."""

    name = "yahoo"

    def history(self, tickers: Sequence[str]) -> PriceHistory:
        def attempt() -> PriceHistory:
            frame = yf.download(
                list(tickers), period="max", auto_adjust=False, actions=True, progress=False
            )
            if frame is None or frame.empty:
                raise http.Transient("empty response")
            close = pd.DataFrame(frame["Close"])
            absent = [t for t in tickers if t not in close or close[t].isna().all()]
            if absent:
                raise http.Transient(f"no prices for {absent}")
            order = list(tickers)
            return PriceHistory(
                pd.DataFrame(frame["Adj Close"])[order],
                close[order],
                pd.DataFrame(frame["Stock Splits"])[order].fillna(0.0),
                pd.DataFrame(frame["Dividends"])[order].fillna(0.0),
            )

        return http.retry(attempt, "yfinance download")


def on_cent_grid(prices: pd.Series) -> bool:
    cents = prices.to_numpy() * 100
    return float(np.mean(np.abs(cents - np.round(cents)) < GRID_TOLERANCE_CENTS)) >= GRID_SHARE


def adjustments(history: PriceHistory) -> list[Adjustment]:
    """List every split the provider reports and whether its prices really include it."""
    found = []
    for ticker in history.close:
        close, splits = history.close[ticker].dropna(), history.splits[ticker]
        events = splits[splits != 0].sort_index()
        undo = 1.0  # product of the later factors that were applied
        for i in range(len(events) - 1, -1, -1):
            date, factor = events.index[i], float(events.iloc[i])
            start = events.index[i - 1] if i else close.index[0]
            stretch = close[(close.index >= start) & (close.index < date)] * undo
            applied: bool | None = None
            if stretch.empty:
                pass
            elif on_cent_grid(stretch):
                applied = False
            elif on_cent_grid(stretch * factor):
                applied, undo = True, undo * factor
            found.append(Adjustment(str(ticker), date, factor, applied))
    return sorted(found, key=lambda a: (a.ticker, a.date))


def correct(
    history: PriceHistory, provider: str, corrections: Sequence[Correction]
) -> PriceHistory:
    """Undo each documented defect, or raise if the provider no longer shows it."""
    present = {(a.ticker, a.date): a for a in adjustments(history)}
    total, close, splits = (
        history.total_return.copy(),
        history.close.copy(),
        history.splits.copy(),
    )
    for c in corrections:
        if c.provider != provider or c.ticker not in close:
            continue
        date = pd.Timestamp(c.date)
        seen = present.get((c.ticker, date))
        if seen is None or not seen.applied or not np.isclose(seen.factor, c.reported_factor):
            raise DataError(
                f"{provider} no longer shows the {c.ticker} {c.date} defect as documented "
                f"({seen}). Review config/corrections.yaml."
            )
        ratio = c.reported_factor / c.correct_factor
        earlier = close.index < date
        total.loc[earlier, c.ticker] *= ratio
        close.loc[earlier, c.ticker] *= ratio
        splits.loc[date, c.ticker] = 0.0 if c.correct_factor == 1 else c.correct_factor
        log.info("%s: undid factor %s on %s", c.ticker, c.reported_factor, c.date)
    return replace(history, total_return=total, close=close, splits=splits)


def load_history(
    provider: PriceProvider, tickers: Sequence[str], ttl_seconds: int = 20 * cache.HOUR
) -> PriceHistory:
    """Return the provider's own figures, uncorrected, fetched at most about once a day."""
    terms.require(provider.name)
    # A hash keeps the path short enough for Windows, whatever the number of tickers.
    key = "history_" + hashlib.sha256("_".join(tickers).encode()).hexdigest()[:12]
    frame = cache.get_or_fetch(
        provider.name, key, lambda: provider.history(tickers).to_frame(), ttl_seconds
    )
    frame.index = pd.DatetimeIndex(frame.index).tz_localize(None).normalize()
    history = PriceHistory.from_frame(frame.sort_index())
    if frame.index.has_duplicates or bool((history.close <= 0).any(axis=None)):
        raise DataError(f"{provider.name} returned duplicate dates or non-positive prices")
    return history


def load_prices(
    provider: PriceProvider, tickers: Sequence[str], corrections: Sequence[Correction]
) -> pd.DataFrame:
    """Return corrected total-return prices, one column per ticker."""
    return correct(load_history(provider, tickers), provider.name, corrections).total_return


# Register a new source here and set `price_provider` in config/sectors.yaml.
PROVIDERS: dict[str, PriceProvider] = {"yahoo": YahooPrices()}
