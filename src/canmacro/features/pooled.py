"""Pooled panel regressions of monthly sector excess returns on the regime.

Two models are reported, because they answer different questions.

1. The pooled model gives each regime one effect shared by every sector, plus sector fixed
   effects. It asks whether the average sector beats the benchmark in a regime. Opposite
   responses cancel in it, so on its own it cannot show that sectors ignore the regime.
2. The joint test gives each sector its own effect in each regime, and asks in one test whether
   any sector's excess return depends on the regime. Nothing cancels.

Standard errors are clustered by month, of which there are 251 or 178. Clustering by sector too
rests on three or four clusters, far below what cluster-robust inference needs, so it is reported
as a sensitivity and decides nothing.

`config/regimes.yaml` defines the regimes. PREREGISTRATION.md fixes the rules used here.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import optimize, stats

from canmacro.features.response import NOT_DISTINGUISHABLE, POWER
from canmacro.validation.bootstrap import CONFIDENCE, Floats

ALPHA = 1 - CONFIDENCE
DIRECTIONS = 500


@dataclass(frozen=True)
class Effect:
    """Mean monthly excess return of the average sector in one regime, percent."""

    regime: str
    months: int
    value: float
    low: float  # 95% interval clustered by month: the primary result
    high: float
    error_month: float
    detectable: float
    # Sensitivity only: clustered by month and sector. NaN when the variance is undefined.
    error_both: float
    low_both: float
    high_both: float
    sector_clusters: int

    @property
    def verdict(self) -> str:
        if self.low <= 0 <= self.high:
            return NOT_DISTINGUISHABLE
        return "above zero in this sample" if self.value > 0 else "below zero in this sample"


@dataclass(frozen=True)
class JointTest:
    question: str
    statistic: float
    restrictions: int
    freedom: int
    p_value: float
    detectable: float  # typical size of effect found 80% of the time, percent a month

    @property
    def verdict(self) -> str:
        return "rejected at 5%" if self.p_value < ALPHA else "not rejected"


@dataclass(frozen=True)
class Pooled:
    effects: list[Effect]
    same_for_all: JointTest
    any_sector: JointTest


def _stack(excess: pd.DataFrame, regime: pd.Series) -> tuple[Floats, Floats, Floats, list[str]]:
    """Returns, regime dummies and sector dummies, one row per month and sector."""
    if excess.isna().any(axis=None) or not excess.index.equals(regime.index):
        raise ValueError("the panel must be complete, with one regime for every month")
    ids = sorted(regime.unique())
    months, sectors = excess.shape
    in_regime = (regime.to_numpy()[:, None] == np.array(ids)).astype(np.float64)
    return (
        excess.to_numpy(dtype=np.float64).ravel(),
        np.repeat(in_regime, sectors, axis=0),
        np.tile(np.eye(sectors), (months, 1)),
        ids,
    )


def _multiplier(freedom: int) -> float:
    return float(stats.t.ppf(1 - ALPHA / 2, freedom) + stats.t.ppf(POWER, freedom))


def _typical_detectable(precision: Floats, basis: Floats, freedom: int, seed: int) -> float:
    """Root-mean-square effect found with 80% power, averaged over random patterns of effects."""
    restrictions = basis.shape[1]
    draws = np.random.default_rng(seed).normal(size=(DIRECTIONS, restrictions)) @ basis.T
    draws /= np.sqrt((draws**2).mean(axis=1, keepdims=True))
    strength = np.einsum("ij,jk,ik->i", draws, precision, draws)
    critical = stats.f.ppf(1 - ALPHA, restrictions, freedom)

    def shortfall(size: float) -> float:
        power = stats.ncf.sf(critical, restrictions, freedom, size**2 * strength)
        return float(power.mean() - POWER)

    top = float(np.sqrt(1000 / np.median(strength)))
    return float(optimize.brentq(shortfall, top / 1e4, top, xtol=1e-6))


def _joint(
    question: str, means: Floats, covariance: Floats, sectors: int, months: int, seed: int
) -> JointTest:
    """Test that each sector's means are equal across regimes. Rows are regime by sector."""
    regimes = len(means) // sectors
    # An orthonormal basis for differences between regimes, within each sector.
    centring = np.eye(regimes) - 1 / regimes
    contrasts = np.linalg.svd(centring)[0][:, : regimes - 1]
    basis = np.kron(contrasts, np.eye(sectors))
    gaps = basis.T @ means
    inverse = np.linalg.inv(basis.T @ covariance @ basis)
    restrictions, freedom = basis.shape[1], months - 1
    statistic = float(gaps @ inverse @ gaps) / restrictions
    return JointTest(
        question,
        statistic,
        restrictions,
        freedom,
        float(stats.f.sf(statistic, restrictions, freedom)),
        _typical_detectable(basis @ inverse @ basis.T, basis, freedom, seed),
    )


def estimate(excess: pd.DataFrame, regime: pd.Series, seed: int) -> Pooled:
    """Fit both models. `excess` is months by sectors, in percent, `regime` one id per month."""
    y, in_regime, in_sector, ids = _stack(excess, regime)
    months, sectors = excess.shape
    month = np.repeat(np.arange(months), sectors)
    sector = np.tile(np.arange(sectors), months)

    # Fixed effects are constrained to sum to zero, so each regime coefficient is the mean
    # excess return of the average sector, and no regime has to serve as the baseline.
    fixed = in_sector[:, :-1] - in_sector[:, -1:]
    model = sm.OLS(y, np.column_stack([in_regime, fixed]))
    by_month = model.fit(cov_type="cluster", cov_kwds={"groups": month})
    by_both = model.fit(cov_type="cluster", cov_kwds={"groups": np.column_stack([month, sector])})
    effects = []
    for i, name in enumerate(ids):
        value = float(by_month.params[i])
        error_month = float(np.sqrt(by_month.cov_params()[i, i]))
        both = float(by_both.cov_params()[i, i])
        error_both = float(np.sqrt(both)) if both > 0 else float("nan")
        reach = error_month * float(stats.t.ppf(1 - ALPHA / 2, months - 1))
        reach_both = error_both * float(stats.t.ppf(1 - ALPHA / 2, sectors - 1))
        effects.append(
            Effect(
                name,
                int(in_regime[:, i].sum()) // sectors,
                value,
                value - reach,
                value + reach,
                error_month,
                error_month * _multiplier(months - 1),
                error_both,
                value - reach_both,
                value + reach_both,
                sectors,
            )
        )
    count = len(ids)
    shared = _joint(
        "The average sector's excess return is the same in every regime",
        by_month.params[:count],
        by_month.cov_params()[:count, :count],
        1,
        months,
        seed,
    )
    cells = (in_regime[:, :, None] * in_sector[:, None, :]).reshape(len(y), -1)
    own = sm.OLS(y, cells).fit(cov_type="cluster", cov_kwds={"groups": month})
    any_sector = _joint(
        "No sector's excess return depends on the regime",
        own.params,
        own.cov_params(),
        sectors,
        months,
        seed,
    )
    return Pooled(effects, shared, any_sector)
