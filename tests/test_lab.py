"""Strategies built in the app. Every price here is invented."""

import json
import subprocess
import sys
from dataclasses import replace
from itertools import pairwise, product
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import register_strategies
from streamlit.testing.v1 import AppTest
from synthetic import CONFIG

from canmacro.app.components import builder, charts, lab_view, session
from canmacro.backtest import strategy as design
from canmacro.backtest.portfolio import CASH, check_weights
from canmacro.backtest.strategy import Signals, Strategy
from canmacro.config import ROOT, load_config
from canmacro.data import DataError
from canmacro.features import study
from canmacro.features.regimes import complete_month_ends
from canmacro.live import expected, signals
from canmacro.validation import (
    assessment,
    bootstrap,
    deflated_sharpe,
    lab,
    market,
    metrics,
    registry,
)

APP = ROOT / "src" / "canmacro" / "app"
PAGE = APP / "pages" / "3_strategy_lab.py"
BANKS, OIL, MINES, POWER = "XFN.TO", "XEG.TO", "XMA.TO", "XUT.TO"
THREE = (BANKS, OIL, MINES)
RSI_DAYS = CONFIG.validation.lab.rsi_days
REGIMES = [r.id for r in CONFIG.regimes.regimes]


@pytest.fixture(scope="module")
def data() -> market.Market:
    days = pd.bdate_range("2001-02-22", "2020-11-30")
    rng, tickers = np.random.default_rng(5), CONFIG.sectors.tickers(optional=False)
    moves = rng.normal(0.0003, 0.01, (len(days), len(tickers)))
    prices = pd.DataFrame(20 * np.exp(moves.cumsum(axis=0)), index=days, columns=tickers)
    ends = complete_month_ends(days)
    regimes = pd.Series([REGIMES[(i // 5) % 4] for i in range(len(ends))], index=ends)
    events = pd.DataFrame({"id": "boc_cut", "date": pd.to_datetime(["2008-03-12", "2013-07-31"])})
    rate = pd.Series(2.0, index=days)
    return market.Market(Signals(prices, regimes, events), rate, "2020-11-30", "invented")


def _build(stances: str = "long short cash", **changes: object) -> Strategy:
    rest: dict[str, object] = {
        "trigger": "regime",
        "setting": REGIMES[0],
        "otherwise": "benchmark",
        "hold_months": 1,
        "transaction_cost_bps": 10.0,
    }
    held = dict(zip(THREE, stances.split(), strict=True))
    return Strategy.from_stances(held, **{**rest, **changes})  # type: ignore[arg-type]


def _targets(strategy: Strategy, data: market.Market, hold: int = 1) -> pd.DataFrame:
    on = design.triggered(strategy, data.signals, RSI_DAYS)
    days = pd.DatetimeIndex(data.signals.prices.loc["2005-12-28":].index)
    return design.targets(strategy, on, hold, days, "XIC.TO")


def test_rsi_matches_a_published_worked_example() -> None:
    # Wilder's 14-day method, on the widely reprinted StockCharts price list.
    closes = [44.3389, 44.0902, 44.1497, 43.6124, 44.3278, 44.8264, 45.0955, 45.4245, 45.8433]
    closes += [46.0826, 45.8931, 46.0328, 45.6140, 46.2820, 46.2820, 46.0028, 46.0328]
    price = pd.Series(closes, index=pd.bdate_range("2010-01-04", periods=len(closes)))
    found = design.rsi(price, 14)
    assert found.to_numpy() == pytest.approx([70.53, 66.32, 66.55], abs=0.01)
    assert design.rsi(price.iloc[:14], 14).empty
    assert (design.rsi(price * 0 + 5, 14) == 50).all()


@pytest.mark.parametrize(
    ("trigger", "setting"),
    [
        ("above_average", 50),
        ("below_average", 200),
        ("rsi_above", 70),
        ("rsi_below", 30),
        ("momentum_rank", 1),
    ],
)
def test_later_prices_never_change_an_earlier_signal(
    data: market.Market, trigger: str, setting: int
) -> None:
    strategy, cut = _build(trigger=trigger, setting=setting), pd.Timestamp("2015-06-30")
    altered = data.signals.prices.copy()
    altered.loc[altered.index > cut] *= np.linspace(3, 0.2, int((altered.index > cut).sum()))[
        :, None
    ]
    changed = Signals(altered, data.signals.regimes, data.signals.episodes)
    before, after = (
        design.triggered(strategy, s, RSI_DAYS).loc[:cut] for s in (data.signals, changed)
    )
    pd.testing.assert_frame_equal(before, after)
    assert before.index[-1] == cut


def test_triggers_agree_with_a_direct_calculation(data: market.Market) -> None:
    prices, day = data.signals.prices, pd.Timestamp("2012-05-31")
    window = prices.loc[:day]
    above = design.triggered(_build(trigger="above_average", setting=50), data.signals, RSI_DAYS)
    for ticker in THREE:
        assert above.loc[day, ticker] == float(
            window[ticker].iloc[-1] > window[ticker].iloc[-50:].mean()
        )
    shared = _build(trigger="above_average", setting=50, watch="benchmark")
    one = design.triggered(shared, data.signals, RSI_DAYS).loc[day]
    assert (one == float(window["XIC.TO"].iloc[-1] > window["XIC.TO"].iloc[-50:].mean())).all()
    rank = design.triggered(_build(trigger="momentum_rank", setting=1), data.signals, RSI_DAYS)
    past = prices.loc["2012-04-30", list(THREE)] / prices.loc["2011-05-31", list(THREE)]
    assert rank.loc[day].idxmax() == past.idxmax()
    assert (rank.sum(axis=1) == 1).all()


@pytest.mark.parametrize("hold", [1, 3])
def test_an_event_is_held_for_exactly_the_months_asked_for(data: market.Market, hold: int) -> None:
    strategy = _build("long long long", trigger="event", setting="boc_cut", otherwise="cash")
    wanted = _targets(strategy, data, hold)
    ends = wanted.loc[wanted.index.isin(complete_month_ends(pd.DatetimeIndex(wanted.index)))]
    invested = [f"{d:%Y-%m}" for d in ends.index[ends[CASH] < 0.5]]
    after = {1: "03", 3: "03 04 05"}, {1: "07", 3: "07 08 09"}
    expected = [f"2008-{m}" for m in after[0][hold].split()]
    expected += [f"2013-{m}" for m in after[1][hold].split()]
    # Each of these month-ends decides the month that follows it.
    assert invested == expected
    assert wanted.loc["2008-03-28", CASH] == 1  # known on 12 March, but traded after month-end


@pytest.mark.parametrize("otherwise", ["cash", "benchmark", "sectors"])
@pytest.mark.parametrize("trigger", [("regime", REGIMES[0]), ("above_average", 50)])
def test_targets_always_balance_and_follow_the_response(
    data: market.Market, otherwise: str, trigger: tuple[str, str | int]
) -> None:
    strategy = _build(trigger=trigger[0], setting=trigger[1], otherwise=otherwise)
    wanted = _targets(strategy, data)
    check_weights(wanted, 1.0)
    on = design.triggered(strategy, data.signals, RSI_DAYS).reindex(wanted.index, method="ffill")
    off = 1 / 3 if otherwise == "sectors" else 0
    for ticker, held in ((BANKS, 1 / 3), (OIL, -1 / 3), (MINES, 0.0)):
        assert list(wanted[ticker]) == pytest.approx([held if x else off for x in on[ticker]])
    idle = [float(x) / 3 if otherwise == "benchmark" else 0.0 for x in 3 - on.sum(axis=1)]
    assert list(wanted["XIC.TO"]) == pytest.approx(idle)


def test_impossible_strategies_are_refused() -> None:
    rest = {"trigger": "regime", "setting": REGIMES[0], "otherwise": "cash", "hold_months": 1}
    rest["transaction_cost_bps"] = 10.0
    with pytest.raises(ValueError, match="refused, not scaled down"):
        Strategy.from_weights({BANKS: 0.7, OIL: -0.4}, 1.0, **rest)
    with pytest.raises(ValueError, match="at least one weight"):
        Strategy.from_weights({BANKS: 0.0}, 1.0, **rest)
    with pytest.raises(ValueError, match="at least one sector"):
        Strategy.from_stances({}, **rest)
    with pytest.raises(ValueError, match="more sectors than top ranks"):
        _build(trigger="momentum_rank", setting=3)
    with pytest.raises(ValueError, match="not a setting"):
        _build(trigger="regime", setting=50)
    kept = Strategy.from_weights({BANKS: 0.5, OIL: -0.25}, 1.0, **rest)
    assert kept.shorts
    assert kept.slots[BANKS] == pytest.approx(2 / 3)
    assert Strategy.model_validate_json(kept.model_dump_json()) == kept


def test_a_strategy_that_always_holds_every_sector_is_the_equal_weight_portfolio(
    data: market.Market,
) -> None:
    result = _run(_build("long long long", otherwise="sectors"), data)
    for sample in ("First 60 months", "Later months", "Whole period"):
        for kind in ("gross", "net"):
            mine = result.metrics[
                (result.metrics["sample"] == sample) & (result.metrics["costs"] == kind)
            ].set_index("portfolio")
            for key in ("cagr", "sharpe", "max_drawdown", "turnover", "cost_bps"):
                figures = mine[key]
                assert figures["Strategy"] == pytest.approx(figures["Equal-weight sectors"])
    # Every holding period is then the same portfolio, so there is no choice to overfit.
    assert np.isnan(result.test["pbo"])
    assert lab.session_verdict(result.test, CONFIG.validation) == "fails"


def _run(strategy: Strategy, data: market.Market, panel: str = "primary") -> lab.Result:
    return lab.evaluate(strategy, panel, CONFIG, data.signals, data.policy_rate, 500)


def test_every_configuration_is_reported_as_a_trial(data: market.Market) -> None:
    result = _run(_build(hold_months=3), data)
    seen = [(t.parameters["hold_months"], t.parameters["timing"]) for t in result.trials]
    assert sorted(seen) == sorted(product([1, 2, 3, 6, 12], ["next_close", "same_close"]))
    assert len({t.config_hash for t in result.trials}) == 10
    # Only the holding period differs, so nothing new was evaluated.
    again = _run(_build(hold_months=6), data)
    assert {t.config_hash for t in again.trials} == {t.config_hash for t in result.trials}
    dearer = _run(_build(hold_months=3, transaction_cost_bps=50.0), data)
    assert not {t.config_hash for t in dearer.trials} & {t.config_hash for t in result.trials}
    assert dearer.test["out_of_sample_net"] < result.test["out_of_sample_net"]


def test_samples_split_after_sixty_months_and_add_up(data: market.Market) -> None:
    result = _run(_build(), data)
    split = pd.Timestamp(str(result.test["split"]))
    assert (split.year, split.month) == (2010, 12)
    net = result.returns["cash"]
    trial = next(
        t
        for t in result.trials
        if t.parameters["timing"] == "next_close" and t.parameters["hold_months"] == 1
    )
    assert trial.in_sample_sharpe == pytest.approx(metrics.sharpe(net.loc[:split]))
    assert result.test["out_of_sample_net"] == pytest.approx(
        metrics.sharpe(net.loc[net.index > split])
    )
    assert result.paths["strategy"].iloc[0] == 1
    # Rounding noise on a portfolio that only holds cash is not a Sharpe ratio.
    assert np.isnan(metrics.sharpe(pd.Series([1e-17, 0.0, -1e-17, 2e-17])))
    assert result.paths["gross_exposure"].max() < 1.1


def test_a_rarely_invested_strategy_is_not_flattered_by_empty_resamples() -> None:
    rng = np.random.default_rng(1)
    market = rng.normal(0.0003, 0.01, 2500)
    ours = np.zeros(2500)
    ours[1200:1220] = 0.004 + rng.normal(0, 0.002, 20)  # one lucky month, otherwise cash
    found = bootstrap.compare_sharpes(ours, market, np.zeros(2500), 10, 252, 1000, 42)
    # Worked out again one resample at a time, scoring zero when only cash was drawn.
    rng = np.random.default_rng(42)
    batches = [bootstrap.resample_counts(2500, found.block_length, 500, rng) for _ in "ab"]
    gaps, empty = [], 0
    for counts in np.concatenate(batches).astype(int):
        mine, other = np.repeat(ours, counts), np.repeat(market, counts)
        empty += not mine.any()
        ratios = [x.mean() / x.std(ddof=1) if x.any() else 0.0 for x in (mine, other)]
        gaps.append((ratios[0] - ratios[1]) * np.sqrt(252))
    assert empty > 100
    reached = sum(g - found.observed >= found.observed for g in gaps)
    assert found.p_value == pytest.approx((1 + reached) / 1001)
    assert found.difference.low == pytest.approx(np.quantile(gaps, 0.025), abs=0.02)


def test_constant_exposure_is_drawn_as_a_flat_line() -> None:
    days = pd.bdate_range("2020-01-01", periods=50)
    noise = 1 + 1e-15 * np.arange(50)
    flat = pd.DataFrame({"gross_exposure": noise, "net_exposure": noise}, index=days)
    low, high = charts.exposure(flat).layout.yaxis.range
    assert low < 0
    assert high > 100
    paths = pd.DataFrame({"strategy": [1.0, 5.0], "benchmark": [1.0, 0.7]}, index=days[:2])
    assert charts.equity(paths, "2020-01-02").layout.yaxis.ticktext == ("0.5", "1", "2", "4", "8")


def test_shorts_pay_to_borrow(data: market.Market) -> None:
    table = _run(_build("short short short", transaction_cost_bps=0.0), data).metrics
    mine = table[(table["portfolio"] == "Strategy") & (table["sample"] == "Whole period")]
    cagr = mine.set_index("costs")["cagr"]
    assert cagr["net"] < cagr["gross"]


@pytest.mark.parametrize("p", [0.0001, 0.04, 0.3, float("nan")])
@pytest.mark.parametrize("pbo", [0.0, 0.2, 0.9, float("nan")])
@pytest.mark.parametrize("dsr", [0.0, 0.9999, None])
def test_a_session_strategy_can_never_pass(p: float, pbo: float, dsr: float | None) -> None:
    keys = ["in_sample_sharpe", "out_of_sample_gross", "out_of_sample_net"]
    keys += ["benchmark_in_sample", "benchmark_out_of_sample"]
    test = pd.Series({**dict.fromkeys(keys, 9.0), "p_value": p, "pbo": pbo})
    shown = None if dsr is None else deflated_sharpe.Deflated(dsr, 9.0, 0.1, 140, 5000, 0, 3)
    marks = CONFIG.validation
    answer = lab.session_verdict(test, marks)
    assert answer in ("fails", "not validated")
    assert (answer == "not validated") == (p < marks.max_p_value and pbo < marks.max_pbo)
    text = lab_view.verdict_box(test, 10, shown, marks)
    assert f"**Verdict: {answer}.**" in text
    assert "pass" not in text.lower()


def test_testing_more_can_only_raise_the_bar() -> None:
    def script() -> None:
        import streamlit as st

        from canmacro.app.components import session
        from canmacro.validation import deflated_sharpe, registry

        borrowed = registry.everything()
        floor = float(borrowed.sharpes("primary", "benchmark").std(ddof=1))
        # A poor strategy widens the spread, then many average ones would narrow it again.
        values = [-3.0] + [float(borrowed.sharpes("primary", "benchmark").mean())] * 40
        for i, value in enumerate(values):
            parameters: dict[str, object] = {"panel": "primary", "n": i}
            session.note_trial(registry.Trial("lab", parameters, 0, 0, 0, "x", value))
            spread = session.spread("primary", "benchmark")
            level = deflated_sharpe.expected_maximum(spread**2, borrowed.count + session.count())
            st.text(f"{level:.9f}")
        st.text(f"{deflated_sharpe.expected_maximum(floor**2, borrowed.count):.9f}")

    app = AppTest.from_function(script, default_timeout=60).run()
    assert not app.exception
    *levels, start = (float(t.value) for t in app.text)
    assert start < levels[0]
    assert all(a < b for a, b in pairwise(levels))


def _open(monkeypatch: pytest.MonkeyPatch, data: market.Market | market.Monthly) -> AppTest:
    monkeypatch.setattr(market, "read", lambda: data)
    builder._series.clear()
    return AppTest.from_file(str(PAGE), default_timeout=120).run()


def test_page_builds_tests_and_counts_a_strategy(
    monkeypatch: pytest.MonkeyPatch, data: market.Market
) -> None:
    before, canonical = registry.PATH.read_bytes(), len(registry.read())
    app = _open(monkeypatch, data)
    assert not app.exception
    assert app.metric[1].value == "0"
    assert any("Data in use: daily returns" in i.value for i in app.info)
    assert "rsi_above" in lab_view.triggers("daily")
    app.selectbox(key="trigger").set_value("above_average").run()
    app.button(key="test").click().run()
    assert not app.exception
    assert app.metric[1].value == "20"
    boxes = [e.value for e in [*app.error, *app.warning] if "Verdict:" in e.value]
    mine = [b for b in boxes if "diagnostic only" in b]
    assert len(mine) == 2
    assert all("Verdict: fails" in b or "Verdict: not validated" in b for b in mine)
    assert all("Session strategy: two tests decide" in b for b in mine)
    others = [b for b in boxes if b not in mine]
    assert len(others) == 2
    assert all("Registered strategy: all three tests decide" in b for b in others)
    rules = [i.value for i in app.info if "Rule used below" in i.value]
    assert ["session" in rules[0], "registered strategy.**" in rules[1]] == [True, True]
    assert any("borrowed from other strategies" in m.value for m in app.markdown)
    assert any("Read the two comparisons with XIC together" in m.value for m in app.markdown)
    assert any("looked better than it was" in i.value for i in app.info)
    rests = next(t.value for t in app.table if "Borrowed N" in t.value)
    assert set(rests["Borrowed N"]) == {str(canonical)}
    assert rests["Session N"].tolist() == ["0", "20", "0", "20"]
    assert rests["Total N"].tolist() == [str(canonical), str(canonical + 20)] * 2
    # Moving a widget without pressing the button evaluates nothing.
    app.selectbox(key="hold").set_value(3).run()
    assert app.metric[1].value == "20"
    # The same strategy with another holding period was already counted.
    app.button(key="test").click().run()
    assert app.metric[1].value == "20"
    assert len(app.session_state[session.TRIED]) == 2
    assert registry.PATH.read_bytes() == before


def test_page_shows_shorts_utilities_and_refusals(
    monkeypatch: pytest.MonkeyPatch, data: market.Market
) -> None:
    app = _open(monkeypatch, data)
    app.multiselect(key="sectors").set_value([BANKS, POWER]).run()
    app.radio(key="mode").set_value("Weights").run()
    app.number_input(key=f"weight {BANKS}").set_value(90).run()
    app.number_input(key=f"weight {POWER}").set_value(-60).run()
    app.button(key="test").click().run()
    assert any("150% of the portfolio" in e.value for e in app.error)
    assert app.metric[1].value == "0"
    assert "Not investment advice" in app.caption[-1].value  # the page is not cut short
    app.number_input(key=f"weight {POWER}").set_value(-10).run()
    app.button(key="test").click().run()
    assert not app.exception
    assert app.metric[1].value == "10"  # one panel only
    assert any("no prices for utilities" in i.value for i in app.info)
    assert any("a year to borrow" in m.value for m in app.markdown)


@pytest.mark.parametrize("kind", ["event", "momentum_rank", "rsi_below"])
def test_every_kind_of_trigger_can_be_tested(
    monkeypatch: pytest.MonkeyPatch, data: market.Market, kind: str
) -> None:
    app = _open(monkeypatch, data)
    app.selectbox(key="trigger").set_value(kind).run()
    if kind == "event":
        app.selectbox(key="event").set_value("boc_cut").run()
    app.button(key="test").click().run()
    assert not app.exception
    assert any("diagnostic only" in e.value for e in [*app.error, *app.warning])


def test_page_explains_when_the_return_series_is_not_included(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with pytest.raises(DataError, match="does not include the daily return series"):
        market.load(tmp_path)

    def absent() -> market.Market:
        raise DataError("this copy of the project does not include the daily return series")

    monkeypatch.setattr(market, "read", absent)
    builder._series.clear()
    app = AppTest.from_file(str(PAGE), default_timeout=120).run()
    assert not app.exception
    assert any("Strategies cannot be tested here" in i.value for i in app.info)
    assert not [b for b in app.button if b.key == "test"]
    assert any("Test case: XIC" in h.value for h in app.header)


def test_app_cannot_reach_any_code_that_downloads() -> None:
    """Imports every page in a clean process and lists the modules that came with it."""
    script = f"""
import ast, importlib, pathlib, sys
for path in pathlib.Path({str(APP)!r}).rglob("*.py"):
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module.startswith("canmacro"):
            module = importlib.import_module(node.module)
            for name in node.names:
                if not hasattr(module, name.name):
                    importlib.import_module(f"{{node.module}}.{{name.name}}")
allowed = {{"canmacro.data." + n for n in ("calendar", "issuer")}}
data = {{m for m in sys.modules if m.startswith("canmacro.data.")}}
print(sorted(data - allowed), "yfinance" in sys.modules)
"""
    found = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True, timeout=120
    )
    assert found.stdout.strip() == "[] False"


def test_saved_returns_give_the_same_signals_and_results(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, data: market.Market
) -> None:
    prices = data.signals.prices.copy()
    prices.loc[:"2012-01-23", POWER] = np.nan  # a fund that starts later
    late = replace(data, signals=replace(data.signals, prices=prices))
    market.save(late, tmp_path)
    stored = pd.read_parquet(tmp_path / "returns.parquet")
    assert stored.iloc[0].drop(market.RATE).isna().all()  # no price level anywhere
    saved = study.load()
    dated = replace(saved, meta={**saved.meta, "data_as_of": data.as_of})
    monkeypatch.setattr(study, "load", lambda: dated)
    back = market.load(tmp_path)
    assert back.input_hash == data.input_hash
    assert back.signals.prices.notna().equals(prices.notna())
    again = replace(back, signals=replace(data.signals, prices=back.signals.prices))
    for trigger, setting in (("rsi_above", 70), ("above_average", 200), ("momentum_rank", 1)):
        strategy = _build(trigger=trigger, setting=setting)
        pd.testing.assert_frame_equal(
            design.triggered(strategy, late.signals, RSI_DAYS),
            design.triggered(strategy, again.signals, RSI_DAYS),
        )
        for panel in ("primary", "secondary"):
            before, after = _run(strategy, late, panel).test, _run(strategy, again, panel).test
            for key in ("out_of_sample_net", "in_sample_sharpe", "p_value", "pbo"):
                assert after[key] == pytest.approx(before[key], rel=1e-9)
    monkeypatch.setattr(study, "load", lambda: saved)
    with pytest.raises(DataError, match="the return series ends on 2020-11-30"):
        market.load(tmp_path)
    gap = prices.copy()
    gap.loc["2015-06-30", OIL] = np.nan
    with pytest.raises(DataError, match="price is missing"):
        market.save(replace(data, signals=replace(data.signals, prices=gap)), tmp_path)


def _monthly(data: market.Market) -> market.Monthly:
    return market.to_monthly(data, CONFIG)


@pytest.mark.parametrize("panel", ["primary", "secondary"])
@pytest.mark.parametrize("trigger", [("regime", REGIMES[0]), ("event", "boc_cut"), ("rank", 1)])
@pytest.mark.parametrize("otherwise", ["cash", "benchmark"])
def test_monthly_version_grows_by_the_same_amount_as_the_daily_one(
    data: market.Market, panel: str, trigger: tuple[str, str | int], otherwise: str
) -> None:
    kind = "momentum_rank" if trigger[0] == "rank" else trigger[0]
    rest = {"trigger": kind, "setting": trigger[1], "otherwise": otherwise, "hold_months": 3}
    daily = _run(_build("long cash long", **rest), data, panel)
    monthly = lab.run(
        _build("long cash long", basis="monthly", **rest), panel, CONFIG, _monthly(data), 500
    )
    assert monthly.periods == 12
    ours, theirs = monthly.paths, daily.paths.reindex(monthly.paths.index)
    for column in ("strategy", "benchmark"):
        assert ours[column].to_numpy() == pytest.approx(theirs[column].to_numpy(), rel=1e-4)
    assert monthly.test["time_on"] == pytest.approx(daily.test["time_on"], abs=0.5)
    # Only the sampling differs, so the split falls one trading day later.
    first, second = (pd.Timestamp(str(x.test["split"])) for x in (daily, monthly))
    assert 0 < (second - first).days < 6


def test_monthly_signals_agree_with_a_direct_calculation(data: market.Market) -> None:
    monthly, prices = _monthly(data), data.signals.prices
    day, ends = pd.Timestamp("2012-05-31"), complete_month_ends(pd.DatetimeIndex(prices.index))
    last_ten = prices.loc[ends[ends <= day][-10:]]
    strategy = _build(basis="monthly", trigger="above_average", setting=10)
    above = design.triggered_monthly(strategy, monthly.signals).loc[day]
    below = design.triggered_monthly(
        strategy.model_copy(update={"trigger": "below_average"}), monthly.signals
    ).loc[day]
    for ticker in THREE:
        assert above[ticker] == float(prices.loc[day, ticker] > last_ten[ticker].mean())
        assert below[ticker] == 1 - above[ticker]
    shared = strategy.model_copy(update={"watch": "benchmark"})
    expected = float(prices.loc[day, "XIC.TO"] > last_ten["XIC.TO"].mean())
    assert (design.triggered_monthly(shared, monthly.signals).loc[day] == expected).all()
    # Momentum is the same signal in both versions.
    for setting in (1, 2):
        rank = _build(trigger="momentum_rank", setting=setting)
        old = design.triggered(rank, data.signals, RSI_DAYS)
        new = design.triggered_monthly(rank, monthly.signals)
        pd.testing.assert_frame_equal(new, old.loc[new.index[0] : new.index[-1]], check_freq=False)
    with pytest.raises(ValueError, match="only the 10-month average is"):
        design.triggered_monthly(strategy.model_copy(update={"setting": 200}), monthly.signals)


def test_monthly_signals_never_use_later_prices(data: market.Market) -> None:
    cut, altered = pd.Timestamp("2015-06-30"), data.signals.prices.copy()
    altered.loc[altered.index > cut] *= 3
    changed = replace(data, signals=replace(data.signals, prices=altered))
    before, after = _monthly(data), _monthly(changed)
    for part in ("above", "ranks"):
        one, two = (getattr(m.signals, part).loc[:cut] for m in (before, after))
        pd.testing.assert_frame_equal(one, two)
    # The signal of the last month-end is traded on the following day, never on its own.
    ends, traded = before.signals.above.index, before.returns.index
    assert (traded > ends).all()
    assert (np.asarray(pd.TimedeltaIndex(traded - ends).days) < 6).all()


def test_published_file_holds_no_prices_and_nothing_daily(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, data: market.Market
) -> None:
    saved = study.load()
    dated = replace(saved, meta={**saved.meta, "data_as_of": data.as_of})
    monkeypatch.setattr(study, "load", lambda: dated)
    monthly = _monthly(data)
    market.save_monthly(monthly, tmp_path)
    back = market.load_monthly(tmp_path)
    pd.testing.assert_frame_equal(back.returns, monthly.returns, check_names=False)
    pd.testing.assert_frame_equal(back.signals.above, monthly.signals.above, check_names=False)
    pd.testing.assert_frame_equal(back.signals.ranks, monthly.signals.ranks, check_names=False)
    monkeypatch.setattr(study, "load", lambda: saved)
    with pytest.raises(DataError, match="Run scripts/export_lab_series"):
        market.load_monthly(tmp_path)
    with pytest.raises(ValueError, match="needs monthly data"):
        lab.run(_build(basis="monthly"), "primary", CONFIG, data, 500)


def test_committed_monthly_file_is_limited_to_what_was_agreed() -> None:
    table = pd.read_csv(market.PUBLISHED / "returns.csv", parse_dates=["month_end", "traded"])
    assert table["traded"].dt.to_period("M").is_unique  # one row a month
    returns = table.filter(like=" return").drop(columns="cash return")
    assert returns.abs().max().max() < 1  # returns, not price levels
    before = table["traded"] <= pd.Timestamp("2006-01-31")
    assert returns[before].isna().all(axis=None)
    assert returns[~before]["XIC.TO return"].notna().all()
    kinds = ("month_end", "traded", " return", " above average", " momentum rank")
    assert all(str(c).endswith(kinds) for c in table)
    assert market.load_monthly().input_hash
    ignored = subprocess.run(
        ["git", "check-ignore", "data/lab/returns.parquet"], cwd=ROOT, capture_output=True
    )
    assert ignored.returncode == 0


def test_monthly_page_says_what_it_uses_and_what_it_leaves_out(
    monkeypatch: pytest.MonkeyPatch, data: market.Market
) -> None:
    app = _open(monkeypatch, _monthly(data))
    assert not app.exception
    note = next(i.value for i in app.info if "Data in use: monthly returns" in i.value)
    assert "RSI are not offered" in note
    assert "may not be redistributed" in note
    assert not [o for o in app.selectbox(key="trigger").options if "RSI" in o]
    app.selectbox(key="trigger").set_value("above_average").run()
    assert any("usual monthly form of the 200-day rule" in c.value for c in app.caption)
    app.button(key="test").click().run()
    assert not app.exception
    assert app.metric[1].value == "10"  # one execution mode
    assert any("10-month average" in m.value for m in app.markdown)
    assert any("square root of 12 months" in c.value for c in app.caption)
    assert not any("same_close" in m.value and "Execution" in m.value for m in app.markdown[:20])
    tried = json.loads(app.session_state[session.TRIED][0])
    assert tried["basis"] == "monthly"
    assert any("Maximum drawdown is understated here" in w.value for w in app.warning)
    assert any("Max drawdown, daily data" in t.value.columns for t in app.table)
    with pytest.raises(ValueError, match="RSI needs daily prices"):
        _build(basis="monthly", trigger="rsi_above", setting=70)


def test_monthly_drawdowns_carry_a_warning_and_the_daily_figure() -> None:
    config, published = load_config(), expected.load()
    rule, monthly = signals.chosen(config), market.load_monthly()
    ours = rule.model_copy(update={"basis": "monthly"})
    result = lab.run(ours, "secondary", config, monthly, 500)
    daily = lab_view.daily_drawdowns(result, ours, published, rule)
    assert daily.notna().all()
    assert (daily < result.metrics["max_drawdown"]).all()  # daily data never looks milder
    rows = result.metrics.assign(daily=daily)
    rows = rows[(rows["sample"] == "Whole period") & (rows["costs"] == "net")]
    equal = rows[rows["portfolio"] == "Equal-weight sectors"].iloc[0]
    shown = (round(equal["max_drawdown"]), round(equal["daily"]))
    assert "shows {}% where daily data shows {}%".format(*shown) in lab_view.DRAWDOWN_WARNING
    assert f"{shown[0] - shown[1]} points too mild" in lab_view.DRAWDOWN_WARNING
    references = pd.read_csv(ROOT / "data" / "results" / "references.csv")
    for column, value in (("panel", "secondary"), ("costs", "net"), ("timing", "next_close")):
        references = references[references[column] == value]
    kept = references.set_index("portfolio")["max_drawdown"]
    for name in ("XIC buy and hold", "Equal-weight sectors"):
        assert rows.set_index("portfolio").loc[name, "daily"] == pytest.approx(kept[name], abs=0.01)

    table = lab_view.monthly_measures(result.metrics, daily)
    columns = list(table.columns)
    marked = next(i for i, c in enumerate(columns) if "understated" in c)
    assert columns[marked + 1] == "Max drawdown, daily data"
    known = lab_view.worst_falls(result, daily)
    assert set(known) == {"XIC", "Strategy"}
    figure = charts.drawdown(result.paths, lab_view.DRAWDOWN_ON_CHART, known)
    assert lab_view.DRAWDOWN_ON_CHART in figure.layout.title.text
    assert len(figure.layout.shapes) == 2
    assert figure.layout.yaxis.range[0] < min(known.values())

    # Another rule has no daily figure, and other costs or periods match nothing they change.
    other = ours.model_copy(update={"hold_months": 3})
    found = lab_view.daily_drawdowns(result, other, published, rule)
    assert set(lab_view.worst_falls(result, found)) == {"XIC"}
    assert "not published" in set(
        lab_view.monthly_measures(result.metrics, found)[columns[marked + 1]]
    )
    dearer = ours.model_copy(update={"transaction_cost_bps": 25.0})
    found = lab_view.daily_drawdowns(result, dearer, published, rule)
    assert found[result.metrics["costs"] == "net"].isna().all()
    moved = replace(result, test=pd.Series({**result.test.to_dict(), "split": "2018-01-02"}))
    assert lab_view.daily_drawdowns(moved, ours, published, rule).isna().all()


def test_deflated_sharpe_decides_for_registered_strategies_only() -> None:
    marks = CONFIG.validation
    figures = {"p_value": 0.01, "pbo": 0.01, "benchmark_probability": 0.5, "benchmark_trials": 40}
    test = pd.Series(figures)
    assert len(assessment.failures(test, marks)) == 1
    assert "fails 1 of 3 tests" in assessment.verdict(test, marks)
    assert lab.failures(test, marks) == []
    assert lab.session_verdict(test, marks) == "not validated"
    better = pd.Series({**figures, "benchmark_probability": 0.99})
    assert "passes all 3 tests" in assessment.verdict(better, marks)
    assert lab.session_verdict(better, marks) == "not validated"


def test_a_missing_regime_month_is_an_error(data: market.Market) -> None:
    signals = data.signals
    short = Signals(signals.prices, signals.regimes.iloc[:-3], signals.episodes)
    with pytest.raises(DataError, match="No regime is saved"):
        design.triggered(_build(), short, RSI_DAYS)


def test_saved_study_supplies_the_signals(data: market.Market) -> None:
    built = market.build(study.load(), data.signals.prices, data.policy_rate)
    assert set(built.signals.regimes) <= set(REGIMES)
    assert built.as_of == "2020-11-30"
    assert built.signals.episodes["date"].dtype.kind == "M"


def test_script_registers_every_attempt_before_judging_any(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, data: market.Market
) -> None:
    ledger, report = tmp_path / "trials.parquet", tmp_path / "lab.md"
    ledger.write_bytes(registry.PATH.read_bytes())
    committed = registry.read()
    wanted = registry.family(CONFIG.validation.lab.family, ledger).count + 40
    monkeypatch.setattr(registry, "PATH", ledger)
    monkeypatch.setattr(register_strategies, "REPORT", report)
    monkeypatch.setattr(register_strategies, "fetch", lambda: data)
    quick = CONFIG.model_copy(
        update={"validation": CONFIG.validation.model_copy(update={"resamples": 1000})}
    )
    monkeypatch.setattr(register_strategies, "load_config", lambda: quick)
    tried = [_build(), _build("short short long", otherwise="cash")]
    source = tmp_path / "strategies.json"
    source.write_text(json.dumps([s.model_dump() for s in tried]), encoding="utf-8")
    assert register_strategies.main([str(source)]) == 0
    family = registry.family(CONFIG.validation.lab.family, ledger)
    assert family.count == wanted
    registry.check_extends(committed, registry.read(ledger))
    text = report.read_text(encoding="utf-8")
    assert text.count(f"Registered strategy: all three tests decide. N = {wanted}") == 4
    assert text.count("## Registered") == 2
    # Both strategies are judged by the full count, not only by their own trials.
    assert text.count(f"| {wanted} |") == 4
    assert "Not investment advice" in text
    # Running the same file again adds no trials and no second copy.
    assert register_strategies.main([str(source)]) == 0
    assert registry.family(CONFIG.validation.lab.family, ledger).count == wanted
    assert report.read_text(encoding="utf-8").count("## Registered") == 2
    source.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="holds no strategies"):
        register_strategies.read(source)
