"""Probability of Backtest Overfitting by Combinatorially Symmetric Cross-Validation.

Bailey, Borwein, Lopez de Prado and Zhu, "The Probability of Backtest Overfitting". History is cut
into S equal blocks. For every way of taking half of them as in-sample, the variant with the best
in-sample Sharpe is ranked on the other half. PBO is the share of splits in which that winner
lands in the bottom half.

The paper prints 12,780 splits for S = 16. The number of ways to choose 8 from 16 is 12,870.
"""

from dataclasses import dataclass
from itertools import combinations

import numpy as np
import pandas as pd

from canmacro.validation.bootstrap import Floats
from canmacro.validation.metrics import TRADING_DAYS


@dataclass(frozen=True)
class Overfitting:
    probability: float
    splits: int
    variants: int
    winner_in_sample: float  # average annualized Sharpe of the in-sample winners
    winner_out_of_sample: float  # and of the same winners on the other half


def _sharpes(total: Floats, squares: Floats, n: int) -> Floats:
    """Sharpe ratio from sums. A variant that never varies, such as all cash, scores zero."""
    mean = total / n
    variance = (squares - n * mean**2) / (n - 1)
    flat = variance <= 1e-18
    result: Floats = np.where(flat, 0.0, mean / np.sqrt(np.where(flat, 1.0, variance)))
    return result


def estimate(excess: pd.DataFrame, blocks: int = 16, periods: int = TRADING_DAYS) -> Overfitting:
    """`excess` holds daily or monthly returns above the risk-free rate, one column per variant."""
    rows, variants = excess.shape
    if blocks < 2 or blocks % 2:
        raise ValueError("CSCV needs an even number of blocks")
    if variants < 2:
        raise ValueError("CSCV needs at least two variants to choose between")
    size = rows // blocks
    if size < 2:
        raise ValueError(f"{rows} rows are too few for {blocks} blocks")
    # Blocks must be equal, so the few oldest rows that do not fit are left out.
    values = excess.to_numpy(dtype=np.float64)[rows - size * blocks :]
    if not np.isfinite(values).all():
        raise ValueError("returns contain missing values")
    cube = values.reshape(blocks, size, variants)
    total, squares = cube.sum(axis=1), (cube**2).sum(axis=1)

    chosen = np.array(list(combinations(range(blocks), blocks // 2)))
    train = np.zeros((len(chosen), blocks))
    np.put_along_axis(train, chosen, 1.0, axis=1)
    half = size * blocks // 2
    inside = _sharpes(train @ total, train @ squares, half)
    outside = _sharpes((1 - train) @ total, (1 - train) @ squares, half)

    each = np.arange(len(chosen))
    winner = inside.argmax(axis=1)
    score = outside[each, winner][:, None]
    tied = np.isclose(outside, score, rtol=1e-9, atol=1e-12)
    below = ((outside < score) & ~tied).sum(axis=1)
    rank = below + (tied.sum(axis=1) + 1) / 2  # 1 is worst; ties share the average rank
    relative = rank / (variants + 1)
    logit = np.log(relative / (1 - relative))
    scale = np.sqrt(periods)
    return Overfitting(
        float((logit <= 0).mean()),
        len(chosen),
        variants,
        float(inside[each, winner].mean() * scale),
        float(score.mean() * scale),
    )
