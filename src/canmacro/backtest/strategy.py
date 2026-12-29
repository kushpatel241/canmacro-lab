"""Strategies a visitor can build: a trigger, a response for each sector, and a holding period.

Signals are read once a month, at its last close, because the portfolio rebalances monthly. Every
row uses only what was known at that close.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Self, get_args

import pandas as pd
from pydantic import Field, model_validator

from canmacro.backtest.portfolio import CASH, TOLERANCE
from canmacro.config import Strict
from canmacro.data import DataError
from canmacro.features.regimes import complete_month_ends

Trigger = Literal[
    "regime", "event", "above_average", "below_average", "rsi_above", "rsi_below", "momentum_rank"
]
PRICE_TRIGGERS = get_args(Trigger)[2:]
Otherwise = Literal["cash", "benchmark", "sectors"]
Basis = Literal["daily", "monthly"]


class Strategy(Strict):
    """Each sector owns a slot. It holds its weight while the trigger is on, and the slot goes to
    `otherwise` while it is off. Whatever is not invested is cash."""

    basis: Basis = "daily"  # which returns it is tested on (PREREGISTRATION.md, section 9)
    trigger: Trigger
    # A regime or event id, a number of days or months, an RSI level, or how many top ranks count.
    setting: str | int
    # Whose price a moving average or RSI reads. "each" switches every sector separately.
    watch: Literal["benchmark", "each"] = "each"
    weights: dict[str, float]
    slots: dict[str, float]
    otherwise: Otherwise
    hold_months: int = Field(ge=1)
    transaction_cost_bps: float = Field(ge=0)

    @model_validator(mode="after")
    def _is_consistent(self) -> Self:
        if not self.slots or set(self.weights) != set(self.slots):
            raise ValueError("choose at least one sector")
        if abs(sum(self.slots.values()) - 1) > TOLERANCE:
            raise ValueError("the slots must add up to 1")
        if any(abs(w) > self.slots[t] + TOLERANCE for t, w in self.weights.items()):
            raise ValueError("a weight is larger than its slot")
        if isinstance(self.setting, str) != (self.trigger in ("regime", "event")):
            raise ValueError(f"{self.setting!r} is not a setting for {self.trigger}")
        if self.basis == "monthly" and self.trigger.startswith("rsi"):
            raise ValueError("RSI needs daily prices, which this version does not have")
        if self.trigger == "momentum_rank" and not 1 <= int(self.setting) < len(self.slots):
            raise ValueError("a momentum rank needs more sectors than top ranks")
        return self

    @property
    def shorts(self) -> bool:
        return any(w < 0 for w in self.weights.values())

    @classmethod
    def from_stances(
        cls, stances: dict[str, Literal["long", "short", "cash"]], **rest: object
    ) -> Self:
        """An equal slot for every sector, held long, short or in cash."""
        slot = 1 / max(len(stances), 1)
        sign = {"long": 1, "short": -1, "cash": 0}
        weights = {t: sign[s] * slot for t, s in stances.items()}
        return cls.model_validate(
            {"weights": weights, "slots": dict.fromkeys(stances, slot), **rest}
        )

    @classmethod
    def from_weights(cls, weights: dict[str, float], max_gross: float, **rest: object) -> Self:
        """Weights as shares of the portfolio. Too much exposure is refused, not scaled down."""
        gross = sum(abs(w) for w in weights.values())
        if gross > max_gross + TOLERANCE:
            raise ValueError(
                f"the weights add up to {gross:.0%} of the portfolio, counting shorts as positive. "
                f"The limit is {max_gross:.0%}. They are refused, not scaled down"
            )
        if gross == 0:
            raise ValueError("at least one weight must differ from zero")
        slots = {t: abs(w) / gross for t, w in weights.items()}
        return cls.model_validate({"weights": weights, "slots": slots, **rest})


@dataclass(frozen=True)
class Signals:
    """What triggers read. Prices are total-return, start as early as possible, benchmark first."""

    prices: pd.DataFrame
    regimes: pd.Series  # regime id at each month-end
    episodes: pd.DataFrame  # event id and date


@dataclass(frozen=True)
class MonthlySignals:
    """What triggers read where daily prices cannot be published. One row per month-end."""

    above: pd.DataFrame  # 1 or 0: did each fund close above its average of month-end closes
    ranks: pd.DataFrame  # 12-1 month momentum among all sectors, 1 is best
    regimes: pd.Series
    episodes: pd.DataFrame
    average_months: int


def rsi(price: pd.Series, days: int) -> pd.Series:
    """Wilder's relative strength index: a plain average first, then his smoothing."""
    moves = price.dropna().diff().iloc[1:]
    if len(moves) < days:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))

    def smooth(x: pd.Series) -> pd.Series:
        first = pd.Series([x.iloc[:days].mean()], index=x.index[days - 1 : days])
        joined = pd.concat([first, x.iloc[days:]])
        smoothed: pd.Series = joined.ewm(alpha=1 / days, adjust=False).mean()
        return smoothed

    up, down = smooth(moves.clip(lower=0)), smooth(-moves.clip(upper=0))
    # With no move at all the index is undefined, and is taken as neutral.
    result: pd.Series = (100 * up / (up + down)).fillna(50.0)
    return result


def _reading(strategy: Strategy, price: pd.Series, rsi_days: int) -> pd.Series:
    """Whether one price triggers, on every day it can be told. Missing before that."""
    level = int(strategy.setting)
    known = price.dropna()
    if strategy.trigger in ("above_average", "below_average"):
        average = known.rolling(level).mean().dropna()
        known = known.loc[average.index]
        on = known > average if strategy.trigger == "above_average" else known < average
    else:
        index = rsi(known, rsi_days)
        on = index > level if strategy.trigger == "rsi_above" else index < level
    return on.astype(float)


def _macro(
    strategy: Strategy, ends: pd.DatetimeIndex, regimes: pd.Series, episodes: pd.DataFrame
) -> pd.DataFrame:
    """Regime and event triggers. They are the same in both versions."""
    if strategy.trigger == "regime":
        missing = ends[(ends >= regimes.index[0]) & ~ends.isin(regimes.index)]
        if len(missing):
            raise DataError(f"No regime is saved for {missing[0]:%Y-%m-%d}. Rerun the study.")
        one = (regimes.reindex(ends).dropna() == strategy.setting).astype(float)
    else:
        mine = episodes.loc[episodes["id"] == strategy.setting, "date"]
        months = pd.DatetimeIndex(mine).to_period("M")
        one = pd.Series(ends.to_period("M").isin(months), index=ends).astype(float)
    return pd.DataFrame(dict.fromkeys(strategy.slots, one))


def triggered_monthly(strategy: Strategy, signals: MonthlySignals) -> pd.DataFrame:
    """The same answer as `triggered`, read from the published monthly signals."""
    tickers = list(strategy.slots)
    match strategy.trigger:
        case "regime" | "event":
            ends = pd.DatetimeIndex(signals.above.index)
            found = _macro(strategy, ends, signals.regimes, signals.episodes)
        case "momentum_rank":
            # Ranking the ranks keeps the order when only some sectors are chosen.
            place = signals.ranks[tickers].dropna().rank(axis=1)
            found = (place <= int(strategy.setting)).astype(float)
        case "above_average" | "below_average":
            if strategy.setting != signals.average_months:
                raise ValueError(f"only the {signals.average_months}-month average is available")
            watched = tickers
            if strategy.watch == "benchmark":
                watched = [str(signals.above.columns[0])] * len(tickers)
            above = pd.DataFrame(
                {t: signals.above[w] for t, w in zip(tickers, watched, strict=True)}
            )
            found = above if strategy.trigger == "above_average" else 1 - above
        case _:
            raise ValueError("RSI needs daily prices")
    return found.dropna()


def triggered(strategy: Strategy, signals: Signals, rsi_days: int) -> pd.DataFrame:
    """1 or 0 for each sector at every month-end from the first at which all can be told."""
    prices, tickers = signals.prices, list(strategy.slots)
    ends = complete_month_ends(pd.DatetimeIndex(prices.index))
    match strategy.trigger:
        case "regime" | "event":
            found = _macro(strategy, ends, signals.regimes, signals.episodes)
        case "momentum_rank":
            # Twelve months back to one month back, which leaves out the latest month.
            monthly = prices.loc[ends, tickers]
            past = (monthly.shift(1) / monthly.shift(12) - 1).dropna()
            place = past.rank(axis=1, ascending=False, method="first")
            found = (place <= int(strategy.setting)).astype(float)
        case _:
            watched = [str(prices.columns[0])] * len(tickers)
            if strategy.watch == "each":
                watched = tickers
            columns = {
                t: _reading(strategy, prices[w], rsi_days)
                for t, w in zip(tickers, watched, strict=True)
            }
            found = pd.DataFrame(columns).reindex(ends)
    return found.dropna()


def targets(
    strategy: Strategy,
    on: pd.DataFrame,
    hold_months: int,
    days: pd.DatetimeIndex,
    benchmark: str,
) -> pd.DataFrame:
    """Daily target weights over `days`, from the first month-end inside them.

    A sector stays on for `hold_months` months after its trigger was last on.
    """
    held = on.rolling(hold_months, min_periods=1).max()
    held = held.loc[(held.index >= days[0]) & (held.index <= days[-1])]
    if held.empty:
        raise ValueError("the trigger cannot be read on any month-end of this panel")
    weights, slots = pd.Series(strategy.weights), pd.Series(strategy.slots)
    idle = (1 - held) * slots
    wanted = held * weights
    if strategy.otherwise == "sectors":
        wanted = wanted + idle
    wanted.insert(0, benchmark, idle.sum(axis=1) if strategy.otherwise == "benchmark" else 0.0)
    wanted[CASH] = 1 - wanted.sum(axis=1)
    return wanted.reindex(days[days >= held.index[0]], method="ffill")


def panel_has(strategy: Strategy, tickers: Sequence[str]) -> bool:
    return set(strategy.slots) <= set(tickers)
