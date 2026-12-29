"""Soft check: compare market-price returns with the issuer's NAV returns, and explain gaps.

The two measure different things, so a gap is expected. It is accepted only when it can be
attributed to the fund's premium or discount to NAV, by ruling out an error in the data:

- An error inside a window is also inside every longer window ending on the same day.
- A premium or discount on the END date shifts every window by the same total amount.
- A premium or discount on a START date affects that one window only.

The one-year window anchors this. Its distributions are all checked against the issuer's
releases, so whatever gap remains there must be premium or discount.
"""

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from canmacro.config import ROOT, Strict
from canmacro.data import DataError

ROUNDING = 0.05  # the issuer publishes one decimal

# The issuer's terms bar republishing its figures, so this file is ignored by git.
LOCAL_FILE = ROOT / "data" / "reference" / "issuer_returns.local.json"


class IssuerFund(Strict):
    source_url: str
    returns: dict[int, float]


class IssuerReturns(Strict):
    """Published NAV total returns, in percent, keyed by ticker and then by years."""

    as_of: dt.date
    captured: dt.date
    funds: dict[str, IssuerFund]


def load_published(path: Path = LOCAL_FILE) -> IssuerReturns:
    if not path.exists():
        raise DataError(
            f"{path} is missing, so returns cannot be checked against the issuer. It is not in "
            "the repository because the issuer's terms bar republishing its figures. The README "
            "explains how to create it."
        )
    return IssuerReturns.model_validate_json(path.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Comparison:
    ticker: str
    years: int
    provider: float
    issuer: float
    reason: str = ""
    passed: bool = False

    @property
    def gap(self) -> float:
        return self.provider - self.issuer

    @property
    def total_gap(self) -> float:
        """Gap over the whole window, in log percent."""
        return float(100 * self.years * np.log((100 + self.provider) / (100 + self.issuer)))

    @property
    def total_rounding(self) -> float:
        return 100 * self.years * ROUNDING / (100 + self.issuer)


def trailing_return(prices: pd.Series, as_of: pd.Timestamp, years: int) -> float:
    """Annualized percent return over `years` to `as_of`, from the last price on each date."""
    history = prices.dropna()
    start_date = as_of - pd.DateOffset(years=years)
    before, until = history.loc[:start_date], history.loc[:as_of]
    if before.empty or (as_of - until.index[-1]).days > 5:
        raise DataError(f"{prices.name} does not cover {years} years to {as_of:%Y-%m-%d}")
    growth = float(until.iloc[-1]) / float(before.iloc[-1])
    return float(100 * (growth ** (1 / years) - 1))


def _reason(
    row: Comparison, rows: Sequence[Comparison], verified: bool, limit: float
) -> tuple[str, bool]:
    if abs(row.gap) > limit:
        return f"UNEXPLAINED: larger than {limit} points", False
    if abs(row.total_gap) <= row.total_rounding:
        return "within the issuer's rounding", True
    year = next(r for r in rows if r.years == 1)
    if not verified:
        return "UNEXPLAINED: the last year's distributions are not verified", False
    if row.years == 1:
        return "premium/discount: every distribution in the window is verified", True

    def beyond_first_year(r: Comparison) -> tuple[float, float]:
        middle, slack = r.total_gap - year.total_gap, r.total_rounding + year.total_rounding
        return middle - slack, middle + slack

    low, high = beyond_first_year(row)
    if low <= 0 <= high:
        return "end-date premium/discount: same total gap as the 1-year window", True
    for longer in (r for r in rows if r.years > row.years):
        other_low, other_high = beyond_first_year(longer)
        if other_high < low or other_low > high:
            return (
                f"start-date premium/discount: absent from the {longer.years}-year window",
                True,
            )
    return "UNEXPLAINED: cannot rule out a data error", False


def compare(
    prices: pd.DataFrame, published: IssuerReturns, verified: set[str], limit: float
) -> list[Comparison]:
    """Compare every window. `verified` holds tickers whose last year of distributions passed."""
    results = []
    for ticker, fund in published.funds.items():
        rows = [
            Comparison(
                ticker,
                years,
                trailing_return(prices[ticker], pd.Timestamp(published.as_of), years),
                value,
            )
            for years, value in sorted(fund.returns.items())
        ]
        for row in rows:
            reason, passed = _reason(row, rows, ticker in verified, limit)
            results.append(
                Comparison(row.ticker, row.years, row.provider, row.issuer, reason, passed)
            )
    return results
