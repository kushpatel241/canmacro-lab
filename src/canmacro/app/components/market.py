"""Prices for the Strategy Lab, loaded in the background.

Raw prices may not be committed, so the app has to fetch them itself after a cold start. That
never happens while a page is being drawn: a worker thread does it, and the page shows that it is
waiting.
"""

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date

import pandas as pd
import streamlit as st

from canmacro.backtest.strategy import Signals
from canmacro.config import load_config
from canmacro.data import equities, loaders
from canmacro.features import study


@dataclass(frozen=True)
class Market:
    signals: Signals
    policy_rate: pd.Series
    as_of: str
    input_hash: str


def load() -> Market:
    """Everything a strategy needs, up to the date of the saved study."""
    config, saved = load_config(), study.load()
    last = pd.Timestamp(str(saved.meta["data_as_of"]))
    prices = equities.load_prices(
        equities.PROVIDERS[config.sectors.price_provider],
        config.sectors.tickers(),
        config.corrections.corrections,
    )
    # The benchmark's own trading days are the calendar.
    prices = prices.loc[prices[config.sectors.benchmark.ticker].notna()].loc[:last]
    rate = config.costs.risk_free_series
    policy_rate = loaders.load(rate, config.series.series[rate], date.today()).loc[:last]
    return build(saved, prices, policy_rate)


def build(saved: study.Study, prices: pd.DataFrame, policy_rate: pd.Series) -> Market:
    months, episodes = saved.months, saved.episodes
    regimes = pd.Series(
        months["regime"].to_numpy(), index=pd.DatetimeIndex(pd.to_datetime(months["month_end"]))
    )
    dated = episodes.assign(date=pd.to_datetime(episodes["date"]))
    return Market(
        Signals(prices, regimes, dated),
        policy_rate,
        f"{prices.index[-1]:%Y-%m-%d}",
        study.input_hash({"policy_rate": policy_rate}, prices),
    )


@st.cache_resource(ttl=12 * 3600, show_spinner=False)
def job() -> "Future[Market]":
    """One load, shared by every visitor."""
    worker = ThreadPoolExecutor(max_workers=1)
    started = worker.submit(load)
    worker.shutdown(wait=False)
    return started
