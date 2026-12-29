"""Each honest test against invented data whose right answer is known beforehand."""

import io
import json
import subprocess
from itertools import combinations, pairwise
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from synthetic import CONFIG, prices

from canmacro.app.components import display
from canmacro.backtest import engine, portfolio, rules
from canmacro.backtest.costs import FREE, CostModel
from canmacro.config import ROOT, Lookbacks
from canmacro.data import DataError
from canmacro.validation import (
    assessment,
    bootstrap,
    deflated_sharpe,
    metrics,
    pbo,
    registry,
    walkforward,
)

YEAR = np.sqrt(252)


@pytest.fixture
def ledger(tmp_path: Path) -> Path:
    path = tmp_path / "trials.parquet"
    pd.DataFrame(columns=list(registry.COLUMNS)).astype(registry.COLUMNS).to_parquet(path)
    return path


def _trial(lookback: int, sharpe: float = 0.5, family: str = "test") -> registry.Trial:
    settings: dict[str, object] = {"lookback": lookback, "panel": "primary"}
    return registry.Trial(family, settings, 0.1, 0.2, sharpe, "2026-01-01", sharpe / 2)


# --- Trial registry ---


def test_registry_counts_each_configuration_once(ledger: Path) -> None:
    assert registry.record([_trial(10), _trial(20), _trial(10)], ledger) == 2
    # The same settings again are not a new trial, even if the figures have moved since.
    assert registry.record([_trial(20, sharpe=0.9), _trial(30)], ledger) == 1
    assert registry.record([_trial(10)], ledger) == 0
    assert registry.record([_trial(10, family="other")], ledger) == 1
    found = registry.family("test", ledger)
    assert found.count == 3
    assert found.sharpes("primary", "cash").tolist() == [0.5, 0.5, 0.5]
    assert found.sharpes("primary", "benchmark").tolist() == [0.25, 0.25, 0.25]
    assert found.sharpes("secondary", "cash").empty


def test_registry_refuses_any_loss_or_change(ledger: Path) -> None:
    registry.record([_trial(10), _trial(20), _trial(30)], ledger)
    rows = registry.read(ledger)
    registry.check_extends(rows.iloc[:2], rows)
    edited = rows.copy()
    edited.loc[1, "full_sample_sharpe"] = 9.0
    for broken in (rows.iloc[:2], rows.iloc[1:], rows.iloc[[0, 2]], rows.iloc[::-1], edited):
        with pytest.raises(DataError, match="append-only"):
            registry.check_extends(rows, broken)


def test_the_app_can_never_write_to_the_registry(
    ledger: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry.record([_trial(10)], ledger)
    before = ledger.read_bytes()
    monkeypatch.setattr("streamlit.runtime.exists", lambda: True)
    with pytest.raises(DataError, match="may not write"):
        registry.record([_trial(20)], ledger)
    assert ledger.read_bytes() == before


def test_a_missing_registry_is_never_replaced_by_an_empty_one(tmp_path: Path) -> None:
    with pytest.raises(DataError, match="Restore it from git"):
        registry.record([_trial(10)], tmp_path / "trials.parquet")
    assert not list(tmp_path.iterdir())


def _git(*command: str) -> bytes:
    return subprocess.run(["git", *command], cwd=ROOT, capture_output=True, check=True).stdout


def test_no_committed_trial_was_ever_removed() -> None:
    if not (ROOT / ".git").exists():
        pytest.skip("not a git checkout, so there is no history to compare with")
    assert _git("rev-parse", "--is-shallow-repository").strip() == b"false", (
        "this check needs the full history: use fetch-depth: 0"
    )
    commits = _git("log", "--reverse", "--format=%H", "--", "data/trials.parquet").split()
    assert commits
    versions = [
        pd.read_parquet(io.BytesIO(_git("show", f"{c.decode()}:data/trials.parquet")))
        for c in commits
    ]
    versions.append(registry.read())
    for before, after in pairwise(versions):
        registry.check_extends(before, after)


# --- Deflated Sharpe Ratio ---


def test_deflated_sharpe_reproduces_the_papers_worked_example() -> None:
    """Bailey and Lopez de Prado (2014), "A numerical example": five years of daily returns."""
    sharpe, variance = 2.5 / np.sqrt(250), 0.5 / 250
    threshold = deflated_sharpe.expected_maximum(variance, 100)
    assert threshold == pytest.approx(0.1132, abs=5e-5)
    fat = deflated_sharpe.probability(sharpe, threshold, 1250, -3, 10)
    assert fat == pytest.approx(0.9004, abs=5e-5)
    # The paper: with 46 trials it passes 95%, and with normal returns 88 trials would have.
    for trials, skew, kurtosis in ((46, -3, 10), (88, 0, 3)):
        level = deflated_sharpe.expected_maximum(variance, trials)
        found = deflated_sharpe.probability(sharpe, level, 1250, skew, kurtosis)
        assert found == pytest.approx(0.9505, abs=5e-5)


def test_expected_maximum_matches_simulated_luck() -> None:
    draws = np.random.default_rng(5).normal(0, 0.03, (20_000, 50)).max(axis=1)
    assert deflated_sharpe.expected_maximum(0.03**2, 50) == pytest.approx(draws.mean(), rel=0.02)
    with pytest.raises(ValueError, match="two trials"):
        deflated_sharpe.expected_maximum(0.1, 1)


def test_more_registered_trials_lower_the_deflated_sharpe(ledger: Path) -> None:
    returns = pd.Series(np.random.default_rng(1).normal(0.0004, 0.01, 2500))
    sharpes = np.random.default_rng(2).normal(0.3, 0.3, 200)
    found = []
    for stop in (5, 50, 200):
        registry.record([_trial(i, float(sharpes[i])) for i in range(stop)], ledger)
        found.append(
            deflated_sharpe.deflate(returns, registry.family("test", ledger), "primary", "cash")
        )
    assert [f.trials for f in found] == [5, 50, 200]
    assert found[0].probability > found[1].probability > found[2].probability
    last = found[2]
    by_hand = sharpes.std(ddof=1) / YEAR
    assert last.threshold / YEAR == pytest.approx(deflated_sharpe.expected_maximum(by_hand**2, 200))
    assert last.sharpe == pytest.approx(returns.mean() / returns.std() * YEAR)
    assert last.kurtosis == pytest.approx(3, abs=0.3)


def test_session_trials_only_raise_the_bar(ledger: Path) -> None:
    returns = pd.Series(np.random.default_rng(1).normal(0.0004, 0.01, 2500))
    sharpes = np.random.default_rng(2).normal(0.3, 0.3, 40)
    registry.record([_trial(i, float(s)) for i, s in enumerate(sharpes)], ledger)
    found = deflated_sharpe.deflate(returns, registry.family("test", ledger), "primary", "cash")
    assert found.with_more_trials(0) is found
    more = found.with_more_trials(60)
    assert (found.trials, more.trials) == (40, 100)
    level = deflated_sharpe.expected_maximum(sharpes.var(ddof=1), 100)
    assert more.threshold == pytest.approx(level)
    assert more.probability < found.probability


def test_holding_the_market_passes_against_cash_but_not_against_the_benchmark(
    ledger: Path,
) -> None:
    """The reason for the second version: a rule that is XIC plus noise has no edge over XIC."""
    rng = np.random.default_rng(6)
    market = rng.normal(0.0008, 0.01, 5000)
    rule = pd.Series(market + rng.normal(0, 0.002, 5000))
    registry.record([_trial(i, s) for i, s in enumerate(rng.normal(0.5, 0.1, 30))], ledger)
    family = registry.family("test", ledger)
    cash = deflated_sharpe.deflate(rule, family, "primary", "cash")
    benchmark = deflated_sharpe.deflate(rule - market, family, "primary", "benchmark")
    assert cash.probability > 0.95 > 0.9 > benchmark.probability


# --- Probability of Backtest Overfitting ---


def _noise(seed: int, variants: int = 20, days: int = 1600) -> pd.DataFrame:
    return pd.DataFrame(np.random.default_rng(seed).normal(0, 0.01, (days, variants)))


def test_a_genuinely_better_variant_is_never_called_overfit() -> None:
    returns = _noise(1)
    returns[7] += 0.01
    found = pbo.estimate(returns)
    assert found.probability == 0
    assert (found.splits, found.variants) == (12_870, 20)
    assert found.winner_out_of_sample > 10


def test_variants_that_only_trade_luck_between_halves_are_always_overfit() -> None:
    """Every variant ends with the same total, so whoever led one half must trail in the other."""
    returns = _noise(2)
    cube = returns.to_numpy().reshape(16, 100, 20)
    # Same variance and the same overall mean for every variant.
    cube = (cube - cube.mean(axis=1, keepdims=True)) / cube.std(axis=1, keepdims=True)
    level = np.random.default_rng(3).normal(0, 0.1, (16, 20))
    cube += (level - level.mean(axis=0))[:, None, :] / level.std(axis=0) * 0.1
    assert pbo.estimate(pd.DataFrame(cube.reshape(1600, 20))).probability == 1


def test_pure_noise_is_overfit_about_half_the_time() -> None:
    found = [pbo.estimate(_noise(seed), 10).probability for seed in range(60)]
    assert np.mean(found) == pytest.approx(0.5, abs=0.08)


def test_cscv_matches_a_plain_loop_and_drops_only_the_oldest_odd_rows() -> None:
    returns = _noise(4, variants=7, days=203)
    returns[3] = returns[2]  # a tie
    returns[5] = 0.0  # a variant that is always in cash
    kept, logits = returns.iloc[3:].reset_index(drop=True), []
    parts = [kept.iloc[k * 50 : (k + 1) * 50] for k in range(4)]
    for chosen in combinations(range(4), 2):
        inside = pd.concat([parts[k] for k in chosen])
        outside = pd.concat([parts[k] for k in range(4) if k not in chosen])
        best = int((inside.mean() / inside.std()).fillna(0).to_numpy().argmax())
        ranks = (outside.mean() / outside.std()).fillna(0).rank().to_numpy()
        share = ranks[best] / 8
        logits.append(np.log(share / (1 - share)))
    found = pbo.estimate(returns, 4)
    assert found.splits == 6
    assert found.probability == pytest.approx(np.mean(np.array(logits) <= 0))


@pytest.mark.parametrize(
    ("frame", "blocks", "reason"),
    [
        (_noise(1), 5, "even number"),
        (_noise(1, variants=1), 4, "two variants"),
        (_noise(1, days=20), 16, "too few"),
        (_noise(1).where(_noise(1) < 0.03), 4, "missing"),
    ],
)
def test_cscv_refuses_unusable_input(frame: pd.DataFrame, blocks: int, reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        pbo.estimate(frame, blocks)


# --- Walk-forward ---

DAYS = pd.bdate_range("2010-01-15", "2018-06-29")
NONE = pd.Series(0.0, index=DAYS)


def _walk(
    funds: pd.DataFrame, costs: CostModel = FREE, simulate: walkforward.Simulate | None = None
) -> walkforward.WalkForward:
    """Each variant holds one fund throughout."""

    def full(weights: pd.DataFrame) -> engine.Backtest:
        on = weights.index
        rule: portfolio.Rule = "first_trading_day_of_month"
        return engine.run(weights, funds.loc[on], NONE.loc[on], costs, rule, "next_close")

    names = [str(name) for name in funds]
    weights = {
        name: portfolio.constant(DAYS, {n: float(n == name) for n in names}) for name in names
    }
    return walkforward.run(weights, simulate or full, NONE, 60, 12)


def _funds(seed: int, drift: tuple[float, ...]) -> pd.DataFrame:
    moves = np.random.default_rng(seed).normal(0, 0.01, (len(DAYS), len(drift)))
    return pd.DataFrame(moves + np.array(drift), index=DAYS, columns=list("ABCDEFGH")[: len(drift)])


def test_windows_expand_yearly_after_sixty_full_months() -> None:
    found = walkforward.decisions(DAYS, 60, 12)
    # January 2010 is incomplete, so training needs February 2010 to January 2015.
    assert found == list(pd.to_datetime(["2015-01-30", "2016-01-29", "2017-01-31", "2018-01-31"]))
    with pytest.raises(ValueError, match="more than 60 months"):
        walkforward.decisions(DAYS[:1200], 60, 12)


def test_a_real_edge_is_chosen_every_time_and_survives_out_of_sample() -> None:
    funds = _funds(1, (0, 0.002, 0))
    found = _walk(funds)
    assert [f.chosen for f in found.folds] == ["B"] * 4
    # Decided at January 30's close, traded at February 2's close, so February 3 earns first.
    assert found.chosen.net.opened == pd.Timestamp("2015-02-02")
    pd.testing.assert_series_equal(
        found.chosen.net.returns, funds["B"].loc["2015-02-03":], check_names=False, check_freq=False
    )


def test_selected_luck_disappears_out_of_sample() -> None:
    """With no edge anywhere, the winner still looks good in training, and only there."""

    def quick(weights: pd.DataFrame) -> engine.Backtest:
        """The full engine without costs, minus its bookkeeping: one fund needs no rebalancing."""
        earned = (weights[list(funds)].shift(2) * funds.loc[weights.index]).sum(axis=1).iloc[2:]
        none = earned * 0
        book = engine.Book(weights.index[1], earned, none, none, none, none, none)
        return engine.Backtest(book, book)

    inside, outside = [], []
    for seed in range(100):
        funds = _funds(seed, (0,) * 8)
        found = _walk(funds, simulate=quick)
        first = found.folds[0]
        training = found.variants[first.chosen].net.returns.loc[: first.decided]
        inside.append(metrics.sharpe(training))
        outside.append(metrics.sharpe(found.chosen.net.returns))
    # The best of 8 worthless funds over 5 years is expected to show about 1.42 / sqrt(5).
    assert np.mean(inside) == pytest.approx(0.64, abs=0.08)
    assert np.mean(outside) == pytest.approx(0, abs=0.15)


def test_choices_never_use_returns_after_the_decision() -> None:
    funds = _funds(3, (0,) * 4)
    before = _walk(funds)
    cut = before.folds[1].decided
    changed = funds.copy()
    changed.loc[changed.index > cut, "D"] += 0.05
    after = _walk(changed)
    assert [f.chosen for f in after.folds[:2]] == [f.chosen for f in before.folds[:2]]
    assert [f.chosen for f in after.folds[2:]] == ["D", "D"]
    earlier = before.chosen.net.returns.loc[:cut]
    pd.testing.assert_series_equal(earlier, after.chosen.net.returns.loc[:cut])


def test_switching_between_variants_pays_trading_costs() -> None:
    funds = _funds(4, (0, 0))
    funds.loc[:"2015-12-31", "A"] += 0.002
    funds.loc["2016-01-01":, "A"] -= 0.02
    found = _walk(funds, CostModel(0.001, 0))
    assert [f.chosen for f in found.folds] == ["A", "A", "B", "B"]
    traded = found.chosen.net.turnover[found.chosen.net.turnover > 0]
    # Opening is 1. Switching sells everything and buys everything: 2.
    assert traded.to_numpy() == pytest.approx([1, 2])
    assert traded.index[1] == pd.Timestamp("2017-02-02")
    assert found.chosen.net.transaction_costs.sum() == pytest.approx(0.003)


def test_variants_must_cover_the_same_days() -> None:
    one = portfolio.constant(DAYS, {"A": 1.0})
    with pytest.raises(ValueError, match="same days"):
        walkforward.run({"x": one, "y": one.iloc[5:]}, lambda _: pytest.fail(), NONE, 60, 12)


# --- Bootstrap of the Sharpe ratio ---


def _compare(ours: np.ndarray, theirs: np.ndarray, resamples: int = 2000) -> bootstrap.Comparison:
    cash = np.zeros(len(ours))
    return bootstrap.compare_sharpes(ours, theirs, cash, len(ours) / 252, 252, resamples, 42)


def test_sharpe_bootstrap_repeats_exactly_and_needs_variation() -> None:
    rng = np.random.default_rng(1)
    ours, theirs = rng.normal(0.0003, 0.01, (2, 800))
    assert _compare(ours, theirs) == _compare(ours, theirs)
    with pytest.raises(ValueError, match="vary"):
        _compare(np.zeros(800), theirs)


def test_a_strategy_equal_to_its_benchmark_has_a_p_value_of_one() -> None:
    returns = np.random.default_rng(2).normal(0.0005, 0.01, 1000)
    found = _compare(returns, returns.copy())
    assert found.p_value == 1
    assert found.observed == pytest.approx(0)


def test_bootstrap_intervals_match_the_known_error_of_a_sharpe_ratio() -> None:
    rng = np.random.default_rng(3)
    ours, theirs = rng.normal(0.0005, 0.01, (2, 2520))
    found = _compare(ours, theirs, 5000)
    # Lo (2002): the standard error is close to sqrt(1 / years) for small Sharpe ratios.
    assert found.sharpe.standard_error == pytest.approx(np.sqrt(1 / 10), rel=0.08)
    assert found.difference.standard_error == pytest.approx(np.sqrt(2 / 10), rel=0.08)
    # The mean return has an error of 1% x sqrt(252) / sqrt(10 years) = 5.0% a year.
    growth = 1 + 0.0005 * 252
    assert found.cagr.standard_error == pytest.approx(5.02 * growth, rel=0.1)


def test_a_clearly_better_strategy_is_detected() -> None:
    rng = np.random.default_rng(4)
    theirs = rng.normal(0, 0.01, 2520)
    assert _compare(theirs + 0.0003 + rng.normal(0, 0.002, 2520), theirs).p_value < 0.01


def test_no_better_strategies_are_rejected_about_one_time_in_twenty() -> None:
    p_values = []
    for seed in range(300):
        market, a, b = np.random.default_rng(seed).normal(0, 0.01, (3, 500))
        p_values.append(_compare(0.0004 + market + a / 2, 0.0004 + market + b / 2, 300).p_value)
    # 300 samples put the rate within about 2.5 points of the truth.
    assert np.mean(np.array(p_values) < 0.05) == pytest.approx(0.05, abs=0.03)
    assert np.mean(p_values) == pytest.approx(0.5, abs=0.06)


# --- The trend rule ---


def test_moving_average_rule_uses_only_prices_known_that_day() -> None:
    price = pd.Series([1.0, 2, 3, 2, 1, 5], index=DAYS[:6], name="X")
    weights = rules.above_moving_average(price, 3)
    # Averages from day 3: 2, 2.33, 2, 2.67.
    assert weights["X"].tolist() == [1, 0, 0, 1]
    assert (weights.sum(axis=1) == 1).all()
    longer = pd.concat([price, pd.Series([99.0], index=DAYS[6:7], name="X")])
    assert rules.above_moving_average(longer, 3).iloc[:4].equals(weights)
    # A later distribution rescales all earlier total-return prices alike.
    assert rules.above_moving_average(price * 0.97, 3).equals(weights)


def test_the_lookback_grid_has_enough_variants_for_cscv() -> None:
    grid = CONFIG.validation.trend.lookback_days.values()
    assert (grid[0], grid[-1], len(grid)) == (10, 300, 30)


# --- All tests together, on invented prices ---


@pytest.fixture(scope="module")
def assessed(tmp_path_factory: pytest.TempPathFactory) -> tuple[assessment.Assessment, Path]:
    folder = tmp_path_factory.mktemp("assessment")
    path = folder / "trials.parquet"
    pd.DataFrame(columns=list(registry.COLUMNS)).astype(registry.COLUMNS).to_parquet(path)
    trend = CONFIG.validation.trend.model_copy(
        update={"lookback_days": Lookbacks(first=20, last=270, step=50)}
    )
    marks = CONFIG.validation.model_copy(update={"resamples": 1000, "trend": trend})
    config = CONFIG.model_copy(update={"validation": marks})
    # Synthetic prices stop in 2016, too early for the real secondary panel.
    longer = prices().set_axis(pd.bdate_range("2003-01-02", periods=len(prices())))
    rate = pd.Series(2.0, index=longer.index, name="boc_policy_rate")
    found = assessment.trend_family(config, longer, rate, path)
    again = assessment.trend_family(config, longer, rate, path)
    pd.testing.assert_frame_equal(found.strategy_tests, again.strategy_tests)
    assessment.save(found, folder)
    return assessment.load(folder), path


def test_every_configuration_is_registered_and_counted(
    assessed: tuple[assessment.Assessment, Path],
) -> None:
    found, path = assessed
    # 6 lookbacks, two panels, two execution modes. Running it twice added nothing.
    assert len(registry.read(path)) == len(found.strategy_variants) == 24
    assert (found.strategy_tests[["cash_trials", "benchmark_trials"]] == 24).all(axis=None)
    best = found.strategy_variants.groupby(["panel", "timing"])["sharpe"].max()
    chosen = found.strategy_tests.set_index(["panel", "timing"])["cash_sharpe"]
    pd.testing.assert_series_equal(best.sort_index(), chosen.sort_index(), check_names=False)


def test_in_sample_and_out_of_sample_are_reported_apart(
    assessed: tuple[assessment.Assessment, Path],
) -> None:
    found, _ = assessed
    tests, folds = found.strategy_tests, found.strategy_folds
    for _, row in tests.iterrows():
        mine = folds[(folds["panel"] == row["panel"]) & (folds["timing"] == row["timing"])]
        first = pd.Timestamp(mine["decided"].iloc[0])
        assert pd.Timestamp(row["opened"]) > first
        start = pd.Timestamp(getattr(CONFIG.sectors.panels, row["panel"]).start)
        assert first.to_period("M") == start.to_period("M") + 60
        table = found.strategy_metrics
        same = (table["panel"] == row["panel"]) & (table["timing"] == row["timing"])
        inside = table[same & (table["sample"] == "in-sample") & (table["costs"] == "net")]
        trained = inside.set_index("portfolio")["sharpe"]
        assert trained["strategy"] == pytest.approx(mine["training_sharpe"].mean(), abs=1e-3)
        assert trained["benchmark"] == pytest.approx(mine["training_benchmark"].mean(), abs=1e-3)
        # Costs can only hurt.
        assert row["out_of_sample_net"] <= row["out_of_sample_gross"]


def test_active_returns_are_measured_against_the_benchmark_on_the_same_days(
    assessed: tuple[assessment.Assessment, Path],
) -> None:
    found, path = assessed
    trials = registry.read(path)
    settings = pd.DataFrame(json.loads(p) for p in trials["parameters"])
    trials = pd.concat([trials, settings], axis=1)
    for _, row in found.strategy_tests.iterrows():
        mine = trials[(trials["panel"] == row["panel"]) & (trials["timing"] == row["timing"])]
        best = mine[mine["lookback_days"] == row["best_lookback"]].iloc[0]
        assert row["benchmark_sharpe"] == pytest.approx(best["full_sample_active_sharpe"], abs=1e-4)
        assert row["benchmark_sharpe"] < row["cash_sharpe"]
        # The saved row is enough to rebuild the result shown on the page.
        rebuilt = assessment.deflated_from(row, "benchmark").with_more_trials(5)
        assert rebuilt.trials == 29


def test_period_table_agrees_with_the_headline_figures(
    assessed: tuple[assessment.Assessment, Path],
) -> None:
    found, _ = assessed
    table = found.strategy_periods
    for _, row in found.strategy_tests.iterrows():
        mine = table[(table["panel"] == row["panel"]) & (table["timing"] == row["timing"])]
        chosen, fixed, _ = (line for _, line in mine.iterrows())
        assert (chosen["series"], fixed["series"], fixed["members"]) == ("chosen", "fixed", 6)
        assert chosen["in_sample"] == pytest.approx(row["in_sample_sharpe"], abs=2e-4)
        assert chosen["out_of_sample"] == pytest.approx(row["out_of_sample_gross"], abs=2e-4)
    late = found.strategy_periods[found.strategy_periods["panel"] == "secondary"]
    # The secondary panel starts after 2009, so leaving out 2008-09 changes nothing.
    assert (late["crisis_share"] == 0).all()
    assert (late["in_sample"] == late["in_sample_calm"]).all()


def _periods(crisis_share: float, chosen_after: float) -> pd.DataFrame:
    shared: dict[str, object] = {
        "panel": "primary",
        "timing": "next_close",
        "crisis_share": crisis_share,
        "windows": 16,
        "training_from": "2005-12-30",
        "tested_from": "2011-01-05",
        "tested_to": "2026-12-24",
    }
    figures = [
        ("chosen", 1, 0.7, 0.75, chosen_after, 1),
        ("fixed", 30, 0.4, 0.55, 0.6, 28),
        ("benchmark", 1, 0.3, 0.5, 0.6, 1),
    ]
    names = ["series", "members", "in_sample", "in_sample_calm", "out_of_sample", "rose"]
    rows = pd.DataFrame([shared | dict(zip(names, f, strict=True)) for f in figures])
    return rows.assign(lead_low=-0.1, lead_high=0.4)


def test_period_note_separates_the_calendar_from_the_choice() -> None:
    text = display.periods_note(_periods(20, 0.8), "primary")
    assert "28 of 30 lookbacks" in text
    assert "by +0.20 on average" in text
    assert "changed by +0.10, which is -0.10 relative to the fixed rules" in text
    assert "the lead was +0.30 in training and +0.20 in testing" in text
    # 0.2 of a 0.3 gap, 0.15 of 0.2, and 0.05 of 0.1.
    assert "closes 67% of the gap for XIC, 75% for the fixed rules and 50% for the yearly" in text
    # With no rise, or no crisis in training, there is no gap for the crisis to explain.
    assert "2008 and 2009" not in display.periods_note(_periods(20, 0.6), "primary")
    assert "2008 and 2009" not in display.periods_note(_periods(0, 0.8), "primary")


def test_selection_note_says_the_lead_shrank_and_never_that_choosing_did_worse() -> None:
    both = pd.concat([_periods(20, 0.8), _periods(0, 0.65).assign(panel="secondary")])
    text = display.selection_note(both)
    assert "a lead of 0.30 beforehand, 0.20 afterwards (-0.10 to +0.40, not dist" in text
    assert "a lead of 0.30 beforehand, 0.05 afterwards" in text
    assert "The pick did not do worse than an average setting" in text
    clear = display.selection_note(both.assign(lead_low=0.1))
    assert "not distinguishable" not in clear


def test_lead_interval_covers_the_truth_and_repeats() -> None:
    rng = np.random.default_rng(3)
    shared = rng.normal(0, 0.01, 4000)
    others = shared[:, None] + rng.normal(0, 0.004, (4000, 5))
    chosen = shared + rng.normal(0.0012, 0.004, 4000)
    first, again = (bootstrap.lead_over_average(chosen, others, 252, 1000, 42) for _ in "ab")
    assert first == again
    truth = 0.0012 / np.hypot(0.01, 0.004) * np.sqrt(252)
    assert first.low < truth < first.high
    level = bootstrap.lead_over_average(others[:, 0], others, 252, 1000, 42)
    assert level.low < 0 < level.high


def _test_row(**changes: float) -> pd.Series:
    return pd.Series(
        {"p_value": 0.01, "pbo": 0.01, "benchmark_probability": 0.99, "benchmark_trials": 9}
        # The version against cash never counts, however good or bad.
        | {"cash_probability": 0.0}
        | changes
    )


@pytest.mark.parametrize(
    ("changes", "count", "words"),
    [
        ({}, 0, "passes all 3 tests, which is not proof"),
        ({"p_value": 0.4}, 1, "fails 1 of 3"),
        ({"pbo": 0.2, "benchmark_probability": 0.5}, 2, "fails 2 of 3"),
        ({"pbo": 0.68, "benchmark_probability": 0.09, "p_value": 0.7}, 3, "likely overfit"),
        ({"p_value": float("nan"), "benchmark_probability": float("nan")}, 2, "fails 2 of 3"),
    ],
)
def test_a_failing_strategy_is_called_failing(
    changes: dict[str, float], count: int, words: str
) -> None:
    row = _test_row(**changes)
    assert len(assessment.failures(row, CONFIG.validation)) == count
    assert words in assessment.verdict(row, CONFIG.validation)


def test_the_verdict_box_shows_every_failure_and_both_panels(
    assessed: tuple[assessment.Assessment, Path],
) -> None:
    found, _ = assessed
    for _, row in found.strategy_tests.iterrows():
        text = display.verdict_box(row, CONFIG.validation, 10)
        # Random prices contain no edge, so this strategy must be shown as failing.
        assert "Verdict: this " in text
        assert text.count("- Fails:") == len(assessment.failures(row, CONFIG.validation)) > 0
        assert f"PBO = {row['pbo']:.2f}" in text
    evidence = display.sharpe_evidence(found.strategy_tests)
    assert evidence["Panel"].unique().tolist() == ["Primary", "Secondary"]
    assert evidence["Execution"].str.contains("not achievable").sum() == 2
    assert "not distinguishable from zero in this sample" in evidence["Difference"].tolist()
    assert len(display.degradation(found.strategy_tests)) == 4
    assert len(display.overfitting(found.strategy_tests)) == 4
    plain, more = (display.deflated(found.strategy_tests, extra) for extra in (0, 7))
    assert len(plain) == 8
    assert "N with this session" not in plain
    assert (more["Trials (N)"] == "24").all()
    assert (more["N with this session"] == "31 (not persisted)").all()
    assert len(display.periods(found.strategy_periods)) == 6
    assert len(display.variants(found.strategy_variants)) == 6
    assert len(display.sample_metrics(found.strategy_metrics, "primary")) == 10
    assert not display.folds(found.strategy_folds, "secondary").empty
