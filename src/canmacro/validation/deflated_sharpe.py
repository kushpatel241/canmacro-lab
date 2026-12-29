"""Deflated Sharpe Ratio (Bailey and Lopez de Prado, 2014).

The probability that a strategy's true Sharpe ratio is above what the luckiest of N worthless
trials would be expected to show. Equations 1 and 2 were read in the paper, and the tests
reproduce its worked example. Sharpe ratios inside the formulas are per day, not annualized.

The paper asks for independent trials. Variants of one rule are not independent, so counting
every one of them overstates N, which lowers the result. It errs on the cautious side.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

from canmacro.validation.metrics import TRADING_DAYS
from canmacro.validation.registry import Family


@dataclass(frozen=True)
class Deflated:
    probability: float
    sharpe: float  # annualized, like the threshold
    threshold: float  # expected best Sharpe among N worthless trials
    trials: int
    observations: int
    skew: float
    kurtosis: float  # 3 for a normal distribution


def expected_maximum(variance: float, trials: int) -> float:
    """Expected best Sharpe ratio among `trials` strategies whose true Sharpe is zero."""
    if trials < 2:
        raise ValueError("deflating a Sharpe ratio needs at least two trials")
    gamma, z = float(np.euler_gamma), stats.norm.ppf
    best = (1 - gamma) * z(1 - 1 / trials) + gamma * z(1 - 1 / (trials * np.e))
    return float(np.sqrt(variance) * best)


def probability(
    sharpe: float, threshold: float, observations: int, skew: float, kurtosis: float
) -> float:
    spread = 1 - skew * sharpe + (kurtosis - 1) / 4 * sharpe**2
    return float(stats.norm.cdf((sharpe - threshold) * np.sqrt(observations - 1) / np.sqrt(spread)))


def deflate(excess: pd.Series, family: Family, panel: str) -> Deflated:
    """Deflate the best strategy on a panel by every trial its family ever registered.

    N counts the whole family, on both panels and in both execution modes. The variance is taken
    across the trials on this panel, because the panels cover different market conditions.
    """
    scale = np.sqrt(TRADING_DAYS)
    values = excess.to_numpy(dtype=np.float64)
    sharpe = float(values.mean() / values.std(ddof=1))
    variance = float(family.sharpes(panel).var(ddof=1)) / TRADING_DAYS
    threshold = expected_maximum(variance, family.count)
    skew, kurtosis = float(stats.skew(values)), float(stats.kurtosis(values, fisher=False))
    return Deflated(
        probability(sharpe, threshold, len(values), skew, kurtosis),
        float(sharpe * scale),
        float(threshold * scale),
        family.count,
        len(values),
        skew,
        kurtosis,
    )
