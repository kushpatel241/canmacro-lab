"""Trading rules that turn prices into target weights.

Every row uses prices up to and including that day's close, so these are price signals and are
traded at the next day's close.
"""

import numpy as np
import pandas as pd

from canmacro.backtest.portfolio import CASH


def above_moving_average(price: pd.Series, lookback: int) -> pd.DataFrame:
    """All in the fund when its price is above its average over `lookback` days, else all cash.

    Days without a full average are left out. With a total-return price, later distributions
    rescale all earlier prices alike, so they cannot change an earlier signal.
    """
    average = price.rolling(lookback).mean().dropna()
    held = (price.loc[average.index] > average).astype(np.float64)
    return pd.DataFrame({str(price.name): held, CASH: 1 - held})
