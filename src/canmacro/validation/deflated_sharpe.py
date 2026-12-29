"""Deflated Sharpe Ratio (Bailey and Lopez de Prado, 2014).

The probability that a strategy's true Sharpe ratio is above what the luckiest of N worthless
trials would be expected to show. Equations 1 and 2 were read in the paper, and the tests
reproduce its worked example. Sharpe ratios inside the formulas are per day or per month, not
annualized.

The paper asks for independent trials. Variants of one rule are not independent, so counting
every one of them overstates N, which lowers the result. It errs on the cautious side.

There are two versions. Against cash, a rule that often holds the benchmark can pass just because
the benchmark rose. Against the benchmark, the same formula is applied to the daily return above
the benchmark's, and that is the version the verdict uses. It is not adjusted for risk.
"""

from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
from scipy import stats

from canmacro.validation.metrics import TRADING_DAYS
from canmacro.validation.registry import Against, Family


@dataclass(frozen=True)
class Deflated:
    probability: float
    sharpe: float  # annualized, like the threshold
    threshold: float  # expected best Sharpe among N worthless trials
    trials: int
    observations: int
    skew: float
    kurtosis: float  # 3 for a normal distribution
    periods: int = TRADING_DAYS  # returns per year

    def with_more_trials(self, extra: int) -> "Deflated":
        """The same result had `extra` more trials been run, with their spread unchanged."""
        if extra == 0:
            return self
        total = self.trials + extra
        rise = expected_maximum(1.0, total) / expected_maximum(1.0, self.trials)
        scale, threshold = np.sqrt(self.periods), self.threshold * rise
        found = probability(
            self.sharpe / scale, threshold / scale, self.observations, self.skew, self.kurtosis
        )
        return replace(self, probability=found, threshold=threshold, trials=total)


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


def _apply(excess: pd.Series, variance: float, trials: int, periods: int) -> Deflated:
    """`variance` is of annualized Sharpe ratios across the trials."""
    variance, scale = variance / periods, np.sqrt(periods)
    values = excess.to_numpy(dtype=np.float64)
    sharpe = float(values.mean() / values.std(ddof=1))
    threshold = expected_maximum(variance, trials)
    skew, kurtosis = float(stats.skew(values)), float(stats.kurtosis(values, fisher=False))
    return Deflated(
        probability(sharpe, threshold, len(values), skew, kurtosis),
        float(sharpe * scale),
        float(threshold * scale),
        trials,
        len(values),
        skew,
        kurtosis,
        periods,
    )


def deflate_borrowed(
    excess: pd.Series, spread: float, trials: int, periods: int = TRADING_DAYS
) -> Deflated | None:
    """A diagnostic for a strategy whose trial count comes from other strategies.

    `spread` is the standard deviation of annualized Sharpe ratios across those trials. None if
    the returns never vary, as when a strategy only ever holds the benchmark.
    """
    if excess.std(ddof=1) <= 1e-12:
        return None
    return _apply(excess, spread**2, trials, periods)


def deflate(
    excess: pd.Series,
    family: Family,
    panel: str,
    against: Against,
    periods: int = TRADING_DAYS,
) -> Deflated:
    """Deflate the best strategy on a panel by every trial its family ever registered.

    `excess` holds its returns above cash or above the benchmark, matching `against`.

    N counts the whole family, on both panels and in both execution modes. The variance is taken
    across the trials on this panel, because the panels cover different market conditions.
    """
    variance = float(family.sharpes(panel, against).var(ddof=1))
    return _apply(excess, variance, family.count, periods)
