"""Invented macro and price data, long enough to exercise both study panels."""

import numpy as np
import pandas as pd

from canmacro.config import load_config

CONFIG = load_config()
LAST_DAY = "2016-12-30"


def _walk(rng: np.random.Generator, n: int, start: float, step: float) -> np.ndarray:
    return start + rng.normal(0, step, n).cumsum()


def macro(last: str = LAST_DAY, seed: int = 7) -> dict[str, pd.Series]:
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("1999-01-01", LAST_DAY)
    months = pd.date_range("1976-01-01", LAST_DAY, freq="MS")
    slow = np.sin(np.arange(len(months)) / 9)
    rate = pd.Series(2.0, index=days)
    for i, day in enumerate(pd.bdate_range("2001-01-15", LAST_DAY, freq="150B")):
        rate.loc[day:] += 0.25 if i % 3 else -0.5
    data = {
        "boc_policy_rate": rate,
        "goc_10y": pd.Series(3 + np.sin(np.arange(len(days)) / 300), index=days),
        "goc_2y": pd.Series(2.7 + 0.8 * np.sin(np.arange(len(days)) / 170), index=days),
        "wti": pd.Series(60 * np.exp(_walk(rng, len(days), 0, 0.02) * 0.6), index=days),
        "usdcad": pd.Series(1.2 * np.exp(_walk(rng, len(days), 0, 0.005) * 0.6), index=days),
        "cpi": pd.Series(
            50 * np.exp(np.cumsum(0.002 + 0.0015 * slow + rng.normal(0, 0.001, len(months)))),
            index=months,
        ),
        "unemployment_rate": pd.Series(7 + slow + rng.normal(0, 0.1, len(months)), index=months),
        "gz_spread": pd.Series(2 + 0.8 * slow + rng.normal(0, 0.2, len(months)), index=months),
    }
    return {k: v.rename(k).loc[:last] for k, v in data.items()}


def prices(last: str = LAST_DAY, seed: int = 11) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2001-02-22", LAST_DAY)
    tickers = CONFIG.sectors.tickers(optional=False)
    moves = rng.normal(0.0003, 0.01, (len(days), len(tickers)))
    return pd.DataFrame(20 * np.exp(moves.cumsum(axis=0)), index=days, columns=tickers).loc[:last]
