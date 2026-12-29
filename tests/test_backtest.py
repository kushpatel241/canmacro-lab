import numpy as np
import pandas as pd
import pytest
from synthetic import CONFIG, macro, prices

from canmacro.backtest import engine, portfolio, references
from canmacro.backtest.costs import FREE, CostModel
from canmacro.data import DataError
from canmacro.data.issuer import IssuerReturns, trailing_return
from canmacro.validation import metrics

FUNDS = ["A", "B", "C"]
COSTS = CostModel(0.001, 0.01 / 252)


def _market(days: int = 750, seed: int = 3) -> tuple[pd.DataFrame, pd.Series]:
    index = pd.bdate_range("2018-01-01", periods=days)
    moves = np.random.default_rng(seed).normal(0.0002, 0.01, (days, len(FUNDS)))
    return pd.DataFrame(moves, index=index, columns=FUNDS), pd.Series(0.0001, index=index)


def _best_fund(returns: pd.DataFrame) -> pd.DataFrame:
    """Everything in whichever fund does best on each row's own day: perfect foresight."""
    best = returns.to_numpy().argmax(axis=1)
    weights = pd.DataFrame(np.eye(len(FUNDS))[best], index=returns.index, columns=FUNDS)
    return weights.assign(cash=0.0)


def test_no_lookahead_perfect_foresight_is_not_rewarded() -> None:
    returns, cash = _market()
    weights = _best_fund(returns)
    cheating = (weights[FUNDS] * returns).sum(axis=1)  # what an engine without a shift would earn
    honest = engine.simulate(weights, returns, cash, FREE, "daily").returns
    assert np.prod(1 + cheating.to_numpy()) > 100  # the signal really is perfect foresight
    assert np.prod(1 + honest.to_numpy()) < 3
    delayed = (weights[FUNDS].shift(1) * returns).sum(axis=1).iloc[1:]
    np.testing.assert_allclose(honest, delayed, atol=1e-12)
    # Control: a signal that already leaks tomorrow's winner is rewarded, so this test can fail.
    leaked = weights.shift(-1).ffill()
    rewarded = engine.simulate(leaked, returns, cash, FREE, "daily").returns
    np.testing.assert_allclose(rewarded, cheating.iloc[1:], atol=1e-12)


@pytest.mark.parametrize("rule", ["first_trading_day_of_month", "daily"])
def test_no_lookahead_later_data_never_changes_earlier_results(rule: portfolio.Rule) -> None:
    returns, cash = _market()
    weights = _best_fund(returns)
    cut = returns.index[400]
    other, _ = _market(seed=9)
    mixed_returns = pd.concat([returns.loc[:cut], other.loc[cut:].iloc[1:]])
    # The weight decided on the cut day may change too: it first matters the day after.
    mixed_weights = _best_fund(mixed_returns)
    mixed_weights.loc[cut] = [0.0, 0.0, 0.0, 1.0]
    before = engine.simulate(weights, returns, cash, COSTS, rule).returns
    after = engine.simulate(mixed_weights, mixed_returns, cash, COSTS, rule).returns
    pd.testing.assert_series_equal(before.loc[:cut], after.loc[:cut])
    assert not np.allclose(before.loc[cut:].iloc[1:], after.loc[cut:].iloc[1:])


def test_engine_matches_a_plain_day_by_day_ledger() -> None:
    """Recompute with an independent loop, including shorts, cash, drift and both costs."""
    returns, cash = _market()
    rng = np.random.default_rng(5)
    raw = rng.uniform(-1, 1, (len(returns), 3))
    raw /= np.abs(raw).sum(axis=1, keepdims=True) * 1.01
    weights = pd.DataFrame(raw, index=returns.index, columns=FUNDS)
    weights["cash"] = 1 - weights.sum(axis=1)
    book = engine.simulate(weights, returns, cash, COSTS, "first_trading_day_of_month")

    holdings, money, value, seen = np.zeros(3), 1.0, 1.0, []
    days = returns.index
    for i in range(1, len(days)):
        if i == 1 or days[i].month != days[i - 1].month:
            target = weights[FUNDS].iloc[i - 1].to_numpy()
            fee = value * COSTS.transaction_rate * np.abs(target - holdings / value).sum()
            holdings = target * (value - fee)
            money = value - fee - holdings.sum()
        interest, borrowed = money * cash.iloc[i], -holdings[holdings < 0].sum()
        holdings = holdings * (1 + returns.iloc[i].to_numpy())
        money += interest - borrowed * COSTS.borrow_daily
        new = holdings.sum() + money
        seen.append(new / value - 1)
        value = new
    np.testing.assert_allclose(book.returns, seen, atol=1e-12)
    assert book.borrow_costs.sum() > 0


def test_costs_are_charged_on_one_way_turnover() -> None:
    days = pd.bdate_range("2020-01-30", "2020-03-06")
    flat = pd.DataFrame(0.0, index=days, columns=["A", "B"])
    weights = pd.DataFrame({"A": 1.0, "B": 0.0, "cash": 0.0}, index=days)
    weights.loc["2020-02-28":, ["A", "B"]] = [0.0, 1.0]  # known on February's last trading day
    zero = pd.Series(0.0, index=days)
    test = engine.run(weights, flat, zero, CostModel(0.001, 0), "first_trading_day_of_month")
    traded = test.net.turnover[test.net.turnover > 0]
    # Buying A, then selling all of A and buying B: 1 + 2.
    assert traded.to_dict() == {days[1]: 1.0, pd.Timestamp("2020-03-02"): 2.0}
    assert (1 + test.net.returns).prod() == pytest.approx(0.999 * 0.998)
    assert (test.gross.returns == 0).all()


def test_cash_earns_the_risk_free_rate_and_shorts_pay_to_borrow() -> None:
    days = pd.bdate_range("2021-01-01", periods=253)
    annual = pd.Series(2.52, index=days)
    cash = engine.daily_risk_free(annual, 252)
    flat = pd.DataFrame({"A": 0.0}, index=days)
    idle = engine.simulate(portfolio.constant(days, {"A": 0.0}), flat, cash, COSTS, "never")
    np.testing.assert_allclose(idle.returns, 0.0001)
    short = portfolio.constant(days, {"A": -1.0})
    book = engine.simulate(short, flat, cash * 0, CostModel(0, 0.01 / 252), "never")
    assert (1 + book.returns).prod() == pytest.approx(0.99, abs=1e-6)
    assert book.gross_exposure.iloc[0] == 1
    assert book.net_exposure.iloc[0] == -1


def test_weights_drift_between_rebalances() -> None:
    days = pd.bdate_range("2021-01-29", "2021-03-02")
    returns = pd.DataFrame({"A": 0.01, "B": 0.0}, index=days)
    zero = pd.Series(0.0, index=days)
    book = engine.simulate(
        portfolio.equal_weight(days, ["A", "B"]), returns, zero, FREE, "first_trading_day_of_month"
    )
    february = 1.01**20
    drifted = february / (february + 1)
    assert book.turnover[pd.Timestamp("2021-03-01")] == pytest.approx(2 * (drifted - 0.5))
    assert (book.turnover > 0).sum() == 2


def _with_hole(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy()
    frame.iloc[4, 0] = np.nan
    return frame


def test_bad_weights_are_refused() -> None:
    returns, cash = _market(30)
    good = portfolio.equal_weight(pd.DatetimeIndex(returns.index), FUNDS)

    def attempt(weights: pd.DataFrame, moves: pd.DataFrame = returns) -> None:
        engine.simulate(weights, moves, cash, FREE, "daily")

    attempt(good)
    attempt(good.assign(A=good["A"] + 5e-9))
    with pytest.raises(ValueError, match="do not add up"):
        attempt(good.assign(A=good["A"] + 1e-6))
    with pytest.raises(ValueError, match="'cash' column"):
        attempt(good[FUNDS])
    with pytest.raises(ValueError, match="refused, not scaled down"):
        attempt(
            portfolio.constant(pd.DatetimeIndex(returns.index), {"A": 1.0, "B": -0.5, "C": 0.5})
        )
    with pytest.raises(ValueError, match="missing values"):
        attempt(_with_hole(good))
    with pytest.raises(ValueError, match="same days"):
        attempt(good.iloc[1:])
    with pytest.raises(ValueError, match="missing values"):
        attempt(good, _with_hole(returns))
    with pytest.raises(ValueError, match="lost everything"):
        attempt(good, returns * 0 - 1)


def test_cost_limits_come_from_config() -> None:
    assert CostModel.from_config(CONFIG.costs).transaction_rate == 0.001
    assert CostModel.from_config(CONFIG.costs, 50).transaction_rate == 0.005
    with pytest.raises(ValueError, match="basis points"):
        CostModel.from_config(CONFIG.costs, 51)


def _book(returns: pd.Series, opened: str) -> engine.Book:
    zero = returns * 0
    return engine.Book(pd.Timestamp(opened), returns, zero, zero, zero, zero, zero)


def test_metrics_against_hand_calculations() -> None:
    days = pd.bdate_range("2021-01-01", "2022-12-30")
    returns = pd.Series(np.where(np.arange(len(days)) % 2, 0.02, -0.01), index=days)
    cash = pd.Series(0.001, index=days)
    book = _book(returns, "2020-12-31")
    found = metrics.summarise(book, _book(returns * 0, "2020-12-31"), cash)
    assert found.volatility == pytest.approx(1.5 * np.sqrt(252), rel=0.002)
    # 521 days, starting with a fall: 261 of -1% and 260 of +2%, with cash earning 0.1%.
    average = (260 * 0.02 - 261 * 0.01) / 521 - 0.001
    assert found.sharpe == pytest.approx(average / 0.015 * np.sqrt(252), rel=0.002)
    downside = 0.011 * np.sqrt(261 / 521)
    assert found.sortino == pytest.approx(average / downside * np.sqrt(252))
    total = 0.99**261 * 1.02**260
    assert found.cagr == pytest.approx(100 * (total ** (365.25 / 729) - 1))
    assert found.hit_rate == 100
    assert found.calmar == pytest.approx(found.cagr / 1.0)


def test_drawdown_counts_a_loss_from_the_first_day() -> None:
    days = pd.bdate_range("2021-01-04", periods=4)
    returns = pd.Series([-0.5, 0.2, 1.0, -0.1], index=days)
    assert metrics.max_drawdown(returns, pd.Timestamp("2021-01-01")) == pytest.approx(-50)


def test_only_full_months_and_years_are_counted() -> None:
    days = pd.bdate_range("2020-12-16", "2022-02-10")
    returns = pd.Series(0.001, index=days)
    months = metrics.monthly(returns, pd.Timestamp("2020-12-15"))
    assert [str(m) for m in months.index[[0, -1]]] == ["2021-01", "2022-01"]
    assert metrics.calendar_years(returns, pd.Timestamp("2020-12-15")).index.tolist() == [2021]


def test_flat_returns_have_no_ratios() -> None:
    flat = pd.Series(0.0, index=pd.bdate_range("2021-01-04", periods=40))
    assert np.isnan(metrics.sharpe(flat))
    assert np.isnan(metrics.sortino(flat))


def test_reference_portfolios_match_their_prices() -> None:
    price, rate = prices(), macro()["boc_policy_rate"]
    found, years = references.run(CONFIG, price, rate)
    assert len(found) == 8
    held = found[(found["portfolio"] == references.BENCHMARK) & (found["panel"] == "primary")]
    window = price["XIC.TO"].loc[pd.Timestamp(CONFIG.sectors.panels.primary.start) :]
    span = (window.index[-1] - window.index[0]).days / 365.25
    expected = 100 * ((window.iloc[-1] / window.iloc[0]) ** (1 / span) - 1)
    assert held.set_index("costs")["cagr"]["gross"] == pytest.approx(expected)
    assert (held.set_index("costs")["cost_bps"] == pd.Series({"gross": 0, "net": 10 / span})).all()
    ends = price["XIC.TO"].groupby(pd.DatetimeIndex(price.index).year).last()
    assert years.set_index("year")[references.BENCHMARK][2010] == pytest.approx(
        100 * (ends[2010] / ends[2009] - 1)
    )
    broken = price.copy()
    broken.loc["2013-05-06", "XFN.TO"] = np.nan
    with pytest.raises(DataError, match="missing prices"):
        references.run(CONFIG, broken, rate)


def test_issuer_comparison_can_pass_and_fail() -> None:
    price, rate = prices()["XIC.TO"], macro()["boc_policy_rate"]
    end = pd.Timestamp("2016-11-30")
    truth = trailing_return(price, end, 3)

    def published(figure: float) -> IssuerReturns:
        fund = {"source_url": "https://example.com", "returns": {3: figure}}
        when = end.date()
        return IssuerReturns.model_validate(
            {"as_of": when, "captured": when, "funds": {"XIC.TO": fund}}
        )

    assert references.matches_issuer(CONFIG, price, rate, published(truth + 0.25)) == {3: True}
    assert references.matches_issuer(CONFIG, price, rate, published(truth + 0.35)) == {3: False}
