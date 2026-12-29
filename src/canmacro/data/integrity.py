"""Hard gate: every adjustment a price provider reports must match the issuer's record."""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

from canmacro.config import CorporateActions, Correction
from canmacro.data.equities import Adjustment, PriceHistory

MAX_DAYS_APART = 5


@dataclass(frozen=True)
class Verdict:
    ticker: str
    date: str
    event: str
    finding: str
    passed: bool


def _judge(a: Adjustment, actions: CorporateActions, corrected: bool) -> Verdict:
    def near(date: object) -> bool:
        return abs((pd.Timestamp(str(date)) - a.date).days) <= MAX_DAYS_APART

    event = f"{a.factor:g} split"
    split = next((s for s in actions.splits if s.ticker == a.ticker and near(s.date)), None)
    paid = next(
        (r for r in actions.reinvested_distributions if r.ticker == a.ticker and near(r.date)),
        None,
    )
    if a.applied is None:
        finding, passed = "prices cannot show whether it was applied", False
    elif split is not None:
        passed = bool(np.isclose(split.ratio, a.factor)) and a.applied
        finding = f"issuer split {split.ratio:g} for 1, {'' if a.applied else 'not '}applied"
    elif paid is None:
        finding, passed = "no issuer record", False
    elif not a.applied:
        finding = f"${paid.amount:g} reinvested distribution, listed but not applied to prices"
        passed = True
    else:
        finding = f"false: ${paid.amount:g} reinvested distribution, unit count unchanged"
        finding += ", corrected" if corrected else ", NOT corrected"
        passed = corrected
    return Verdict(a.ticker, f"{a.date:%Y-%m-%d}", event, finding, passed)


def check_splits(
    found: Sequence[Adjustment],
    actions: CorporateActions,
    corrections: Sequence[Correction],
    tickers: Sequence[str],
) -> list[Verdict]:
    """Judge each reported split, then look for issuer splits the provider missed."""
    fixed = {(c.ticker, pd.Timestamp(c.date)) for c in corrections}
    verdicts = [_judge(a, actions, (a.ticker, a.date) in fixed) for a in found]
    for s in actions.splits:
        seen = any(
            a.ticker == s.ticker and abs((pd.Timestamp(s.date) - a.date).days) <= MAX_DAYS_APART
            for a in found
        )
        if s.ticker in tickers and not seen:
            verdicts.append(
                Verdict(s.ticker, str(s.date), f"{s.ratio:g} split", "missing at provider", False)
            )
    return verdicts


def check_unlisted(history: PriceHistory, found: Sequence[Adjustment]) -> list[Verdict]:
    """Undo the listed splits. Any stretch still off the cent grid hides another adjustment."""
    verdicts = []
    for ticker in history.close:
        raw = history.close[ticker].dropna().copy()
        for a in found:
            if a.ticker == ticker and a.applied:
                raw.loc[raw.index < a.date] *= a.factor
        cents = raw * 100
        off = (cents - cents.round()).abs() >= 0.1
        worst = off.groupby(pd.DatetimeIndex(raw.index).year).mean()
        passed = bool(worst.max() <= 0.02)
        finding = f"{off.sum()} of {len(raw)} closes off the cent grid"
        verdicts.append(Verdict(str(ticker), "all days", "unlisted", finding, passed))
    return verdicts


def check_distributions(history: PriceHistory, actions: CorporateActions) -> list[Verdict]:
    """Compare cash distributions with the issuer's releases, for the months on record."""
    verdicts = []
    tickers = sorted({t for m in actions.cash_distributions for t in m.amounts})
    for ticker in tickers:
        paid, wrong = history.distributions[ticker], []
        count = 0
        for month in actions.cash_distributions:
            ours = paid.loc[f"{month.month:%Y-%m}"]
            ours = ours[ours != 0]
            expected = month.amounts.get(ticker)
            count += expected is not None
            # Providers round to a tenth of a cent.
            matches = (
                ours.empty
                if expected is None
                else len(ours) == 1 and abs(float(ours.iloc[0]) - expected) <= 0.00051
            )
            if not matches:
                wrong.append(f"{month.month:%Y-%m}: {ours.tolist()} against {expected}")
        finding = "; ".join(wrong) or f"all {count} match the issuer's releases"
        first, last = actions.cash_distributions[0].month, actions.cash_distributions[-1].month
        span = f"{first:%Y-%m} to {last:%Y-%m}"
        verdicts.append(Verdict(ticker, span, "cash distributions", finding, not wrong))
    return verdicts
