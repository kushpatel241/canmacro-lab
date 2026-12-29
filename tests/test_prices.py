from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yfinance

from canmacro.config import ROOT, Correction, load_config
from canmacro.data import DataError, cache, equities, http, integrity, issuer, terms
from canmacro.data.equities import PriceHistory

CONFIG = load_config()
CORRECTIONS = CONFIG.corrections.corrections
DAYS = pd.bdate_range("2020-01-01", "2026-12-24")


def market(ticker: str, growth: float = 0.1) -> pd.Series:
    """Prices as traded, in whole cents."""
    rng = np.random.default_rng(42)
    drift = np.log(1 + growth) / 252
    path = 40 * np.exp((drift + rng.normal(0, 0.005, len(DAYS))).cumsum())
    return pd.Series(path.round(2), index=DAYS, name=ticker)


def reported(traded: pd.Series, factors: dict[str, float], applied: bool = True) -> PriceHistory:
    """What a provider shows after listing `factors` and, if `applied`, using them."""
    close, splits = traded.copy(), pd.Series(0.0, index=DAYS, name=traded.name)
    for day, factor in factors.items():
        splits[day] = factor
        if applied:
            close.loc[close.index < day] /= factor
    none = pd.Series(0.0, index=DAYS, name=traded.name).to_frame()
    return PriceHistory(close.to_frame(), close.to_frame(), splits.to_frame(), none)


def known_factors(ticker: str) -> dict[str, float]:
    return {str(c.date): c.reported_factor for c in CORRECTIONS if c.ticker == ticker}


@pytest.mark.parametrize("fix", CORRECTIONS, ids=lambda c: f"{c.ticker}-{c.date}")
def test_each_correction_restores_the_traded_prices(fix: Correction) -> None:
    traded = market(fix.ticker)
    broken = reported(traded, known_factors(fix.ticker))
    day = pd.Timestamp(fix.date)
    before = DAYS[day > DAYS][-1]
    false_move = np.log(broken.total_return.loc[day] / broken.total_return.loc[before]).iloc[0]
    true_move = np.log(traded[day] / traded[before])
    assert false_move - true_move == pytest.approx(np.log(fix.reported_factor))

    repaired = equities.correct(broken, "yahoo", CORRECTIONS)
    np.testing.assert_allclose(repaired.total_return[fix.ticker], traded)
    assert repaired.splits.loc[day, fix.ticker] == 0


@pytest.mark.parametrize("fix", CORRECTIONS, ids=lambda c: f"{c.ticker}-{c.date}")
def test_each_correction_stops_if_the_provider_fixes_the_defect(fix: Correction) -> None:
    others = {d: f for d, f in known_factors(fix.ticker).items() if d != str(fix.date)}
    with pytest.raises(DataError, match="no longer shows"):
        equities.correct(reported(market(fix.ticker), others), "yahoo", CORRECTIONS)


@pytest.mark.parametrize("fix", CORRECTIONS, ids=lambda c: f"{c.ticker}-{c.date}")
def test_each_correction_matches_the_issuer_record(fix: Correction) -> None:
    record = [
        r
        for r in CONFIG.actions.reinvested_distributions
        if (r.ticker, r.date) == (fix.ticker, fix.date)
    ]
    assert len(record) == 1
    assert record[0].source_url == fix.source_url
    assert f"${record[0].amount}" in fix.issuer_evidence


@pytest.mark.parametrize(
    ("ticker", "day", "factor"),
    [
        ("XUT.TO", "2021-12-30", 0.983),
        ("XST.TO", "2021-12-30", 0.988),
        ("XST.TO", "2024-12-30", 0.967),
    ],
)
def test_factors_listed_but_not_applied_are_left_alone(
    ticker: str, day: str, factor: float
) -> None:
    history = reported(market(ticker), {day: factor}, applied=False)
    found = equities.adjustments(history)
    assert [a.applied for a in found] == [False]
    assert equities.correct(history, "yahoo", CORRECTIONS).total_return.equals(history.total_return)
    assert integrity.check_splits(found, CONFIG.actions, CORRECTIONS, [])[0].passed


def verdicts(history: PriceHistory, corrections: list[Correction]) -> list[integrity.Verdict]:
    return integrity.check_splits(
        equities.adjustments(history), CONFIG.actions, corrections, [str(t) for t in history.close]
    )


def test_gate_fails_the_false_split_until_it_is_corrected() -> None:
    history = reported(market("XIC.TO"), {"2021-12-30": 0.987})
    judged = [v for v in verdicts(history, []) if v.date == "2021-12-30"]
    assert [v.passed for v in judged] == [False]
    judged = [v for v in verdicts(history, CORRECTIONS) if v.date == "2021-12-30"]
    assert [v.passed for v in judged] == [True]


def test_gate_fails_uncorroborated_wrong_and_missing_splits() -> None:
    unknown = verdicts(reported(market("XUT.TO"), {"2023-05-01": 2.0}), [])
    assert (unknown[0].finding, unknown[0].passed) == ("no issuer record", False)
    wrong = verdicts(reported(market("XST.TO"), {"2024-08-09": 3.0}), [])
    assert not wrong[0].passed
    right = verdicts(reported(market("XST.TO"), {"2024-08-09": 2.0}), [])
    assert right[0].passed
    missing = verdicts(reported(market("XST.TO"), {}), [])
    assert [v.finding for v in missing] == ["missing at provider"]


def test_gate_finds_an_adjustment_the_provider_never_listed() -> None:
    honest = reported(market("XUT.TO"), {})
    assert integrity.check_unlisted(honest, [])[0].passed
    hidden = reported(market("XUT.TO"), {"2023-05-01": 0.98})
    hidden.splits.loc[:] = 0.0
    assert not integrity.check_unlisted(hidden, equities.adjustments(hidden))[0].passed


def test_gate_checks_cash_distributions() -> None:
    tickers = sorted({t for m in CONFIG.actions.cash_distributions for t in m.amounts})
    paid = pd.DataFrame(0.0, index=DAYS, columns=tickers)
    for month in CONFIG.actions.cash_distributions:
        day = DAYS[pd.Timestamp(month.month) <= DAYS][10]
        for ticker, amount in month.amounts.items():
            paid.loc[day, ticker] = round(amount, 3)
    history = PriceHistory(paid, paid, paid, paid)
    assert all(v.passed for v in integrity.check_distributions(history, CONFIG.actions))
    paid.loc["2026-02-10", "XEG.TO"] = 0.1  # a payment the issuer never announced
    paid.loc["2026-06-01":"2026-06-30", "XUT.TO"] = 0.0  # a missing one
    failed = [
        v.ticker for v in integrity.check_distributions(history, CONFIG.actions) if not v.passed
    ]
    assert failed == ["XEG.TO", "XUT.TO"]


def explain(total_gaps: list[float], verified: bool = True) -> list[bool]:
    """Judge windows whose whole-period gaps, in log percent, are given. Returns are invented."""
    rows = [
        issuer.Comparison("X", y, 100 * ((1 + r / 100) * np.exp(g / 100 / y) - 1), r)
        for y, g, r in zip((1, 3, 5, 10), total_gaps, (10.0, 8.0, 9.0, 7.0), strict=True)
    ]
    return [issuer._reason(r, rows, verified, 0.5)[1] for r in rows]


def test_an_uncorrected_false_split_cannot_be_explained_away() -> None:
    """A 0.987 factor four years ago lowers the 5 and 10-year windows by the same 1.3%."""
    false_split = 100 * np.log(0.987)
    premium = -0.2
    broken = [premium, premium, premium + false_split, premium + false_split]
    assert explain(broken) == [True, True, False, False]
    assert explain([premium] * 4) == [True, True, True, True]


def test_gaps_are_attributed_only_with_evidence() -> None:
    # A five-year gap that is gone over ten years can only come from its start date.
    assert all(explain([-0.2, -0.2, -0.9, 0.3]))
    assert explain([-0.2, -0.2, -0.9, -0.9])[2] is False
    assert explain([-0.2, -0.2, -0.9, 0.3], verified=False)[0] is False
    assert explain([-0.7, -0.2, 0.0, 0.0])[0] is False  # above the 0.5 limit


def test_missing_issuer_figures_stop_the_check(tmp_path: Path) -> None:
    with pytest.raises(DataError, match="bar republishing"):
        issuer.load_published(tmp_path / "absent.json")


def test_issuer_figures_load_and_are_compared(tmp_path: Path) -> None:
    path = tmp_path / "issuer.json"
    path.write_text(
        '{"as_of": "2026-11-30", "captured": "2026-12-01", "funds":'
        ' {"XIC.TO": {"source_url": "https://example.com", "returns": {"1": 10.0, "3": 9.0}}}}',
        encoding="utf-8",
    )
    prices = market("XIC.TO").to_frame()
    rows = issuer.compare(prices, issuer.load_published(path), {"XIC.TO"}, 0.5)
    assert [r.years for r in rows] == [1, 3]
    assert all(r.reason for r in rows)


def test_git_ignores_the_issuer_figures() -> None:
    root = ROOT
    rules = (root / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "data/reference/*.local.*" in rules
    assert issuer.LOCAL_FILE.relative_to(root).match("data/reference/*.local.*")


def test_trailing_return() -> None:
    prices = market("XIC.TO")
    as_of = pd.Timestamp("2026-11-30")
    start = prices.loc[:"2021-11-30"].iloc[-1]
    expected = 100 * ((prices["2026-11-30"] / start) ** (1 / 5) - 1)
    assert issuer.trailing_return(prices, as_of, 5) == pytest.approx(expected)
    with pytest.raises(DataError, match="does not cover 10 years"):
        issuer.trailing_return(prices, as_of, 10)


class FakeProvider:
    name = "fake"

    def __init__(self, first: float) -> None:
        self.first = first

    def history(self, tickers: Sequence[str]) -> PriceHistory:
        close = pd.DataFrame({t: [self.first, 2.0] for t in tickers}, index=DAYS[:2])
        return PriceHistory(close, close, close * 0, close * 0)


def test_any_reviewed_provider_fits_the_interface(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cache.get_or_fetch, "__defaults__", (tmp_path,))
    with pytest.raises(DataError, match="Review its terms first"):
        equities.load_prices(FakeProvider(1.0), ["A", "B"], CORRECTIONS)
    monkeypatch.setattr(terms, "require", lambda name: None)
    prices = equities.load_prices(FakeProvider(1.0), ["A", "B"], CORRECTIONS)
    assert list(prices.columns) == ["A", "B"]
    with pytest.raises(DataError, match="non-positive"):
        equities.load_prices(FakeProvider(0.0), ["C"], [])


def test_yahoo_is_batched_and_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def download(tickers: list[str], **options: object) -> pd.DataFrame:
        assert options["actions"] is True
        calls.append(tickers)
        if len(calls) == 1:
            return pd.DataFrame()
        fields = ["Close", "Adj Close", "Stock Splits", "Dividends"]
        columns = pd.MultiIndex.from_product([fields, tickers])
        return pd.DataFrame(1.0, index=DAYS[:2], columns=columns)

    monkeypatch.setattr(yfinance, "download", download)
    monkeypatch.setattr(http.time, "sleep", lambda s: None)  # type: ignore[attr-defined]
    history = equities.YahooPrices().history(["XIC.TO", "XFN.TO"])
    assert calls == [["XIC.TO", "XFN.TO"]] * 2
    assert list(history.total_return.columns) == ["XIC.TO", "XFN.TO"]
