"""The live record, on invented data. Nothing here touches the real files in live/."""

import datetime as dt
import hashlib
import json
import subprocess
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from typing import Any

import generate_signal
import numpy as np
import pandas as pd
import pytest
import yaml
from scipy import stats
from streamlit.testing.v1 import AppTest
from synthetic import CONFIG, macro, prices

from canmacro.app.components import live_view
from canmacro.backtest import strategy as design
from canmacro.backtest.strategy import Signals, Strategy
from canmacro.config import ROOT, load_config
from canmacro.data import DataError
from canmacro.features import regimes
from canmacro.live import expected, ledger, sharper, signals
from canmacro.validation import assessment, lab, registry

PAGE = ROOT / "src" / "canmacro" / "app" / "pages" / "4_live_portfolio.py"
MACRO, PRICES = macro(), prices()
BANKS, OIL, MINES = "XFN.TO", "XEG.TO", "XMA.TO"
RULE = Strategy.from_stances(
    {OIL: "long", MINES: "long"},
    trigger="regime",
    setting="growth_up_inflation_up",
    otherwise="benchmark",
    hold_months=1,
    transaction_cost_bps=10.0,
)
BOTH = {"id": signals.identity(RULE), "rule": RULE.model_dump()}


def _evening(day: str, hour: int = 18) -> dt.datetime:
    return dt.datetime.fromisoformat(day).replace(hour=hour, tzinfo=signals.TORONTO)


def _signal(day: str, rule: Strategy = RULE) -> dict[str, Any]:
    return signals.build(rule, CONFIG, MACRO, PRICES, _evening(day))


def _data() -> Signals:
    days = pd.DatetimeIndex(PRICES.index)
    months = regimes.classify(CONFIG.regimes, MACRO, CONFIG.series.series, days)
    used = PRICES.loc["2005-12-28":, ["XIC.TO", OIL, MINES]]
    return Signals(used, months["regime"], pd.DataFrame({"id": [], "date": []}))


def _targets(data: Signals) -> pd.DataFrame:
    on = design.triggered(RULE, data, 14)
    return design.targets(RULE, on, 1, pd.DatetimeIndex(data.prices.index), "XIC.TO")


def _compute(found: pd.DataFrame, data: Signals) -> pd.DataFrame:
    return ledger.compute(found, RULE, data, MACRO["boc_policy_rate"], CONFIG)


# --- The signal ---


def test_a_month_that_ends_on_good_friday_is_over_on_thursday() -> None:
    def last(end: str) -> str:
        days = pd.bdate_range("2024-01-02", end)
        return f"{regimes.complete_month_ends(days)[-1]:%Y-%m-%d}"

    assert last("2024-03-27") == "2024-02-29"
    assert last("2024-03-28") == "2024-03-28"  # Friday the 29th was a holiday
    assert last("2024-05-30") == "2024-04-30"  # an ordinary Friday still to come
    assert last("2024-05-31") == "2024-05-31"


def test_signal_says_what_the_backtest_would_hold_and_describes_its_inputs() -> None:
    data = _data()
    wanted = _targets(data)
    for day in ("2014-06-30", "2014-07-02", "2015-02-27", "2016-08-31"):
        signal = _signal(day)
        assert signal["date"] == day
        expected_row = wanted.loc[day]
        assert signal["target_weights"] == pytest.approx(expected_row.to_dict())
        assert signal["regime"]["id"] == data.regimes.loc[:day].iloc[-1]
        assert signal["regime"]["read_at"] == f"{data.regimes.loc[:day].index[-1]:%Y-%m-%d}"
    assert {OIL, MINES, "XIC.TO", "cpi", "gz_spread"} <= set(signal["data"])
    assert BANKS not in signal["data"]
    assert "not a recommendation" in signal["note"]
    # The hash can be reproduced with nothing but text.
    series = MACRO["cpi"].loc[:"2016-08-31"]
    text = "".join(f"{d:%Y-%m-%d},{float(v)!r}\n" for d, v in series.items())
    assert signal["data"]["cpi"]["sha256"] == hashlib.sha256(text.encode()).hexdigest()
    # No input value is published, only its date, count and hash.
    assert all(
        set(v) == {"last_observation", "observations", "sha256"} for v in signal["data"].values()
    )


def test_signal_ignores_everything_after_its_day() -> None:
    day = "2014-06-30"
    later_prices, later_macro = PRICES.copy(), {k: v.copy() for k, v in MACRO.items()}
    later_prices.loc["2014-07-01":] *= 5
    for series in later_macro.values():
        series.loc["2014-07-01":] *= -3
    changed = signals.build(RULE, CONFIG, later_macro, later_prices, _evening(day))
    assert changed == _signal(day)


def test_signal_is_only_made_on_its_own_day_after_the_close() -> None:
    with pytest.raises(signals.NoTradingToday, match="2014-06-30"):  # the evening after
        signals.build(RULE, CONFIG, MACRO, PRICES.loc[:"2014-06-30"], _evening("2014-07-01"))
    with pytest.raises(DataError, match="close is not known yet"):
        signals.build(RULE, CONFIG, MACRO, PRICES, _evening("2014-06-30", hour=11))
    # Late in the evening it is already tomorrow in UTC, but not in Toronto.
    late = dt.datetime(2014, 7, 1, 1, 30, tzinfo=dt.UTC)
    assert signals.build(RULE, CONFIG, MACRO, PRICES, late)["date"] == "2014-06-30"
    broken = PRICES.copy()
    broken.loc["2014-06-30", OIL] = np.nan
    with pytest.raises(DataError, match="No price today"):
        signals.build(RULE, CONFIG, MACRO, broken, _evening("2014-06-30"))


def test_event_rules_work_live_too() -> None:
    rule = RULE.model_copy(update={"trigger": "event", "setting": "boc_cut", "hold_months": 12})
    found = signals.build(rule, CONFIG, MACRO, PRICES, _evening("2014-06-30"))
    assert sum(found["target_weights"].values()) == pytest.approx(1)  # type: ignore[attr-defined]


def test_a_signal_is_never_rewritten_and_one_rule_is_followed(tmp_path: Path) -> None:
    signal = _signal("2014-06-30")
    path = signals.save(signal, tmp_path)
    with pytest.raises(DataError, match="never rewritten"):
        signals.save({**signal, "note": "changed"}, tmp_path)
    assert json.loads(path.read_text(encoding="utf-8")) == signal
    signals.save(_signal("2014-07-02"), tmp_path)
    assert signals.weights(signals.read(tmp_path)).index[0] == pd.Timestamp("2014-06-30")
    other = RULE.model_copy(update={"transaction_cost_bps": 20.0})
    signals.save(_signal("2014-07-03", other), tmp_path)
    with pytest.raises(DataError, match="another rule"):
        signals.read(tmp_path)


def test_only_a_chosen_and_registered_rule_may_go_live(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def with_rule(rule: dict[str, object] | None) -> Any:
        return CONFIG.model_copy(update={"live": CONFIG.live.model_copy(update={"strategy": rule})})

    with pytest.raises(DataError, match="No live rule has been chosen"):
        signals.chosen(with_rule(None))
    assert signals.chosen(with_rule(RULE.model_dump())) == RULE
    with pytest.raises(DataError, match="must be a daily one"):
        signals.chosen(with_rule({**RULE.model_dump(), "basis": "monthly"}))

    path = tmp_path / "trials.parquet"
    pd.DataFrame(columns=list(registry.COLUMNS)).astype(registry.COLUMNS).to_parquet(path)
    with pytest.raises(DataError, match="not in the trial registry"):
        signals.require_registered(RULE, CONFIG, path)
    # The primary trials come from a real run. The invented data is too short for the secondary.
    full = Signals(
        PRICES[CONFIG.sectors.tickers(optional=False)], _data().regimes, _data().episodes
    )
    rate, second = MACRO["boc_policy_rate"], CONFIG.sectors.panels.secondary
    registry.record(lab.evaluate(RULE, "primary", CONFIG, full, rate, 500).trials, path)
    with pytest.raises(DataError, match="not in the trial registry"):
        signals.require_registered(RULE, CONFIG, path)
    named = lab.parameters(RULE, 1, "secondary", second, "next_close", CONFIG)
    registry.record([registry.Trial("strategy_lab", named, 0.1, 0.1, 0.1, "2016-12-30", 0.1)], path)
    signals.require_registered(RULE, CONFIG, path)

    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with pytest.raises(DataError, match="Only the GitHub Actions job"):
        signals.require_actions()


# --- The ledger ---


def test_live_returns_equal_the_backtest_when_nothing_is_revised() -> None:
    data = _data()
    launch = _targets(data).loc["2013-12-31":"2015-06-30"]
    data = Signals(data.prices.loc[:"2015-06-30"], data.regimes, data.episodes)
    rows = _compute(launch, data)
    # Decided at one close, traded at the next, and first earning a day later.
    assert rows["date"].iloc[0] == launch.index[2]
    assert rows["date"].iloc[-1] == launch.index[-1]
    # Opening costs apart, the record matches a backtest that has run for years.
    assert rows["portfolio_return"].iloc[1:].to_numpy() == pytest.approx(
        rows["backtest_return"].iloc[1:].to_numpy(), abs=2e-6
    )
    # One month by hand: the weights known on the last day of a month, bought a day later.
    held = json.loads(str(rows.set_index("date").loc["2014-03-14", "target_weights"]))
    assert held == {k: pytest.approx(v) for k, v in launch.loc["2014-02-28"].items() if v}
    assert _compute(launch.iloc[-2:], data).empty


def test_ledger_built_day_by_day_equals_one_built_at_once() -> None:
    data, wanted = _data(), _targets(_data()).loc["2014-01-28":"2014-03-10"]
    text = ledger.HEADER
    for day in wanted.index:
        known = Signals(data.prices.loc[:day], data.regimes.loc[:day], data.episodes)
        before = text
        text = ledger.extend(text, _compute(wanted.loc[:day], known))
        assert text.startswith(before)
        assert len(text.splitlines()) - len(before.splitlines()) <= 1
    whole = Signals(data.prices.loc[: wanted.index[-1]], data.regimes, data.episodes)
    assert text == ledger.extend(ledger.HEADER, _compute(wanted, whole))
    assert len(text.splitlines()) - 1 == len(wanted) - 2


def test_a_missing_day_leaves_the_last_signal_in_force(tmp_path: Path) -> None:
    data, wanted = _data(), _targets(_data()).loc["2014-01-28":"2014-02-14"]
    data = Signals(data.prices.loc[: wanted.index[-1]], data.regimes, data.episodes)
    gap = wanted.drop(pd.Timestamp("2014-02-06"))
    pd.testing.assert_frame_equal(_compute(gap, data), _compute(wanted, data))
    with pytest.raises(DataError, match="without prices"):
        _compute(wanted.set_axis(wanted.index + pd.Timedelta(hours=1)), data)


def test_ledger_rows_never_change(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    data, wanted = _data(), _targets(_data()).loc["2014-01-28":"2014-02-14"]
    data = Signals(data.prices.loc[: wanted.index[-1]], data.regimes, data.episodes)
    rows = _compute(wanted, data)
    path = tmp_path / "ledger.csv"
    path.write_text(ledger.HEADER, encoding="utf-8", newline="\n")
    text = ledger.extend(ledger.HEADER, rows.iloc[:-2])
    ledger.save(text, path)
    lines = text.splitlines(keepends=True)
    for altered in (
        text.replace(lines[2], lines[2].replace(".", ".1", 1)),  # a changed value
        "".join(lines[:-1]),  # a removed row
        "".join([lines[0], *lines[2:], lines[1]]),  # another order
    ):
        with pytest.raises(DataError, match="append-only"):
            ledger.save(altered, path)
    assert path.read_text(encoding="utf-8") == text
    # Data restated later is reported, and the old rows stay.
    restated = rows.assign(portfolio_return=rows["portfolio_return"] + 0.01)
    longer = ledger.extend(text, restated)
    assert longer.startswith(text)
    assert "stay as they were recorded" in caplog.text
    ledger.save(longer, path)
    assert len(ledger.read(path)) == len(rows)


def _git(*command: str) -> str:
    done = subprocess.run(["git", *command], cwd=ROOT, capture_output=True, check=True)
    return done.stdout.decode().replace("\r\n", "\n")


def test_no_committed_live_record_was_ever_changed() -> None:
    if not (ROOT / ".git").exists():
        pytest.skip("not a git checkout, so there is no history to compare with")
    assert _git("rev-parse", "--is-shallow-repository").strip() == "false"
    commits = _git("log", "--reverse", "--format=%H", "--", "live/ledger.csv").split()
    versions = [_git("show", f"{c}:live/ledger.csv") for c in commits]
    versions.append(ledger.PATH.read_text(encoding="utf-8"))
    # The header gained a column before the launch, while there were no rows to change.
    started = [v for v in versions if len(v.splitlines()) > 1]
    for before, after in pairwise(started):
        ledger.check_extends(before, after)
    assert not started or len(versions[-1].splitlines()) > 1
    changed = _git("log", "--diff-filter=MDR", "--format=%H", "--", "live/signals/*.json")
    assert changed == "", "a committed signal was changed or removed"


# --- The expected range ---


def test_expected_range_matches_theory_for_independent_returns() -> None:
    rng = np.random.default_rng(4)
    returns = pd.Series(rng.normal(0.0004, 0.01, 4000))
    fan = expected.own_range(returns, 250, 4000, 42)
    shares = list(expected.SHARES)
    logs = np.log1p(returns)
    for day in (20, 250):
        centre, spread = logs.mean() * day, logs.std() * np.sqrt(day)
        theory = np.exp([centre - 1.96 * spread, centre, centre + 1.96 * spread])
        assert fan.loc[day, shares].to_numpy() == pytest.approx(theory, rel=0.02)
    pd.testing.assert_frame_equal(fan, expected.own_range(returns, 250, 4000, 42))
    with pytest.raises(ValueError, match="shorter than"):
        expected.own_range(returns.iloc[:100], 250, 500, 42)


def test_range_against_xic_matches_theory_and_allows_for_clusters() -> None:
    rng, shares = np.random.default_rng(3), list(expected.SHARES)
    gaps = pd.Series(rng.normal(0.0003, 0.004, 5000))
    chance, _ = expected.relative_range(gaps, True, 500, 4000, 42)
    spread = gaps.std() * np.sqrt(500)
    assert chance.loc[500, shares].to_numpy() == pytest.approx(
        np.exp([-1.96 * spread, 0, 1.96 * spread]), rel=0.02
    )
    kept, _ = expected.relative_range(gaps, False, 500, 4000, 42)
    moved = kept["middle"] / chance["middle"]
    assert moved.loc[500] == pytest.approx(np.exp(500 * gaps.mean()), rel=1e-4)
    # Two-sided at 5% with 80% power needs 2.80 standard errors.
    yearly = 2.8016 * gaps.std() / np.sqrt(500) * 252
    assert expected.detectable_gap(chance) == pytest.approx(100 * np.expm1(yearly), rel=0.05)
    years = (2.8016 * gaps.std() / gaps.mean()) ** 2 / 252
    assert expected.years_to_detect(gaps, chance) == pytest.approx(years, rel=0.05)
    assert expected.years_to_detect(-gaps, chance) is None
    spells = np.repeat(rng.random(50) < 0.3, 100)  # away from XIC for 100 days at a time
    clustered = pd.Series(np.where(spells, rng.normal(0, 0.008, 5000), 0.0))
    _, block = expected.relative_range(clustered, True, 500, 500, 42)
    assert block > 50


def test_signal_path_matches_theory_and_starts_from_the_latest_regime() -> None:
    rng, months = np.random.default_rng(1), 600
    lengths = pd.Series(np.full(months, 21))
    labels = pd.Series(np.where(rng.random(months) < 0.3, "on", "off"))
    ranges, block, reached = sharper.signal_path(
        labels, lengths, "on", [126, 252], 10_000, 42, enough=63
    )
    assert block < 2  # the months are independent, so the count is binomial
    low, high = stats.binom(12, (labels == "on").mean()).ppf([0.025, 0.975])
    assert (ranges[1].low, ranges[1].high) == pytest.approx((100 * low / 12, 100 * high / 12))
    chance = 100 * stats.binom(6, (labels == "on").mean()).sf(2)  # 63 days are 3 months of 6
    assert reached[0] == pytest.approx(chance, abs=2)

    spells = pd.Series(np.repeat(np.tile(["on", "off"], 30), 10))
    lasting = [
        sharper.signal_path(spells[:end], lengths[:end], "on", [126], 5000, 42)[0][0].middle
        for end in (595, 605 - 20)  # the latest month is off, then on
    ]
    assert lasting[0] < lasting[1]
    with pytest.raises(ValueError, match="shorter than the horizon"):
        sharper.share_on(np.ones((1, 2), dtype=bool), np.array([[20, 20]]), 126)


def test_tracking_error_matches_theory() -> None:
    gaps = pd.Series(np.random.default_rng(2).normal(0, 0.01, 1600))
    ranges, _ = sharper.tracking_error(gaps, [63, 252], 5000, 42)
    for found in ranges:
        theory = np.sqrt(stats.chi2(found.days).ppf([0.025, 0.975]) / found.days)
        yearly = 100 * gaps.std() * np.sqrt(252)
        assert (found.low, found.high) == pytest.approx(tuple(yearly * theory), rel=0.02)
        assert found.widened == 0
    with pytest.raises(ValueError, match="fewer days away"):
        sharper.tracking_error(gaps[:100], [252], 500, 42)


def test_an_interval_that_missed_the_past_is_widened() -> None:
    drawn, past = np.linspace(40, 60, 1001), np.linspace(30, 70, 1001)
    points = sharper.check(126, drawn, past, in_ratio=False)
    assert points.inside < 90
    assert ((past >= points.low) & (past <= points.high)).mean() >= 0.95
    assert points.low + points.high == pytest.approx(100)  # as many points at both ends
    ratio = sharper.check(126, drawn, past, in_ratio=True)
    assert ((past >= ratio.low) & (past <= ratio.high)).mean() >= 0.95
    assert ratio.low * ratio.widened == pytest.approx(40.5)
    assert ratio.high / ratio.widened == pytest.approx(59.5)
    wide, narrow = (
        replace(points, low=0.0, high=90.0),
        replace(points, days=252, low=10.0, high=50.0),
    )
    assert sharper.resolves([wide, narrow], 50) == 252
    assert sharper.resolves([wide, replace(wide, days=756)], 50) == 756


def _test_row(p_value: float, difference_high: float) -> pd.Series:
    return pd.Series(
        {
            "p_value": p_value,
            "pbo": 0.01,
            "benchmark_probability": 0.99,
            "benchmark_trials": 20,
            "difference_high": difference_high,
        }
    )


def test_anything_unclear_is_predicted_to_be_noise() -> None:
    marks = CONFIG.validation
    good, poor, unclear = _test_row(0.01, 0.9), _test_row(0.9, -0.1), _test_row(0.4, 0.3)
    assert expected.predict([good, good], marks) == "edge"
    assert expected.predict([poor, poor], marks) == "shortfall"
    for mixed in ([good, unclear], [poor, unclear], [good, poor], [unclear, unclear]):
        assert expected.predict(mixed, marks) == "within noise"


def test_published_prediction_belongs_to_the_live_rule() -> None:
    config = load_config()
    published, strategy = expected.load(), signals.chosen(config)
    assert published.meta["strategy_id"] == signals.identity(strategy)
    signals.require_registered(strategy, config)
    rows = [row for _, row in published.tests.iterrows()]
    assert [row["panel"] for row in rows] == ["primary", "secondary"]
    assert published.meta["prediction"] == expected.predict(rows, config.validation)
    for row in rows:
        assert row["verdict"] == assessment.verdict(row, config.validation)
    assert len(published.path) == config.live.checkpoints[-1]
    report = (ROOT / "data" / "live_backtest.md").read_text(encoding="utf-8")
    for text in (
        live_view.found(published),
        live_view.prediction(published, config),
        live_view.signal_path(published, config),
        live_view.tracking_error(published, config),
    ):
        assert text in report


FROZEN = ("expected.csv", "expected.json", "tests.csv", "metrics.csv", "sharper.json")


def test_every_published_file_is_covered_by_the_lock() -> None:
    saved = {p.name for p in (ROOT / "data" / "results").glob("live_*")}
    assert saved == {f"live_{name}" for name in FROZEN}


def test_rule_and_prediction_are_frozen_by_the_first_signal() -> None:
    """A changed rule is a new record, never a revision of this one."""
    if not (ROOT / ".git").exists():
        pytest.skip("not a git checkout, so there is no history to compare with")
    added = _git(
        "log", "--reverse", "--diff-filter=A", "--format=%H", "--", "live/signals/*.json"
    ).split()
    if not added:
        return  # the record has not started
    fixed = [f"data/results/live_{name}" for name in FROZEN]
    for path in [*fixed, "data/live_backtest.md", "config/live.yaml"]:
        _git("cat-file", "-e", f"{added[0]}~1:{path}")  # published before the first signal
        assert _git("diff", added[0], "--", path) == "", f"{path} changed after the record began"


# --- The script and the workflow ---


def test_script_runs_day_after_day_and_writes_nothing_half_done(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder, path = tmp_path / "signals", tmp_path / "ledger.csv"
    path.write_text(ledger.HEADER, encoding="utf-8", newline="\n")
    live = CONFIG.live.model_copy(update={"strategy": RULE.model_dump()})
    monkeypatch.setattr(
        generate_signal, "load_config", lambda: CONFIG.model_copy(update={"live": live})
    )
    monkeypatch.setattr(generate_signal, "load_local_env", lambda: None)
    monkeypatch.setattr(generate_signal, "fetch", lambda config, today: (MACRO, PRICES))
    monkeypatch.setattr(signals, "require_registered", lambda *_: None)
    meta: dict[str, object] = {"strategy_id": signals.identity(RULE)}
    empty = pd.DataFrame()
    monkeypatch.setattr(expected, "load", lambda: expected.Expected(empty, empty, empty, meta, {}))
    monkeypatch.setattr(ledger, "PATH", path)
    real_read, real_save, real_write = signals.read, signals.save, ledger.save
    monkeypatch.setattr(signals, "read", lambda: real_read(folder))
    monkeypatch.setattr(signals, "save", lambda s: real_save(s, folder))
    monkeypatch.setattr(ledger, "save", lambda text: real_write(text, path))
    clock = {"now": _evening("2014-02-24")}
    limits = live.sharper.model_copy(update={"start_by": dt.date(2014, 2, 1)})
    late = live.model_copy(update={"sharper": limits})
    monkeypatch.setattr(generate_signal, "clock", lambda: clock["now"])
    preview = tmp_path / "preview.json"
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with pytest.raises(DataError, match="Only the GitHub Actions job"):
        generate_signal.main([])
    assert generate_signal.main(["--preview", str(preview)]) == 0
    shown = json.loads(preview.read_text(encoding="utf-8"))
    assert "PREVIEW" in shown["note"]
    assert shown["date"] == "2016-12-30"  # the newest day with prices
    assert not folder.exists()

    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    with monkeypatch.context() as after:  # a late start needs new predictions first
        after.setattr(
            generate_signal, "load_config", lambda: CONFIG.model_copy(update={"live": late})
        )
        with pytest.raises(SystemExit, match="held for a start by 2014-02-01"):
            generate_signal.main([])
        assert not folder.exists()
    days = ["2014-02-24", "2014-02-25", "2014-02-26", "2014-02-27", "2014-02-28", "2014-03-03"]
    for count, day in enumerate(days):
        clock["now"] = _evening(day)
        assert generate_signal.main([]) == 0
        assert len(list(folder.iterdir())) == count + 1
        assert len(ledger.read(path)) == max(count - 1, 0)
    kept = path.read_text(encoding="utf-8")
    assert generate_signal.main([]) == 0  # a second run on the same day
    assert "already saved" in capsys.readouterr().out
    assert path.read_text(encoding="utf-8") == kept
    clock["now"] = _evening("2014-03-08")  # a Saturday
    assert generate_signal.main([]) == 0
    monkeypatch.setattr(
        generate_signal, "ledger_text", lambda *_: (_ for _ in ()).throw(DataError("broken"))
    )
    clock["now"] = _evening("2014-03-04")
    with pytest.raises(DataError, match="broken"):
        generate_signal.main([])
    assert len(list(folder.iterdir())) == len(days)
    assert path.read_text(encoding="utf-8") == kept


def test_workflow_commits_only_after_every_step_has_succeeded() -> None:
    text = (ROOT / ".github" / "workflows" / "daily.yml").read_text(encoding="utf-8")
    flow = yaml.safe_load(text)
    job = flow["jobs"]["signal"]
    assert len(flow[True]["schedule"]) == 2  # YAML reads the key `on` as true
    assert job["permissions"] == {"contents": "write"}
    assert job["env"]["TZ"] == "America/Toronto"
    assert flow["defaults"]["run"]["shell"] == "bash"
    steps = job["steps"]
    assert steps[0]["with"]["persist-credentials"] is True
    runs = [s.get("run", "") for s in steps]
    refresh, make, commit = (
        next(i for i, r in enumerate(runs) if word in r)
        for word in ("refresh_data.py", "generate_signal.py", "git commit")
    )
    assert refresh < make < commit
    assert "always" not in str(steps[commit]["if"])
    assert "git add live data/vintages data/news\n" in runs[commit]


# --- The page ---


def _page() -> AppTest:
    app = AppTest.from_file(str(PAGE), default_timeout=60).run()
    assert not app.exception
    assert any("research experiment, not a recommendation" in i.value for i in app.info)
    assert any("Not investment advice" in w.value for w in app.warning)
    return app


def test_page_says_when_the_record_has_not_started(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(signals, "read", lambda: [])
    assert any("has not started" in i.value for i in _page().info)
    first: list[dict[str, Any]] = [_signal("2014-02-24")]
    monkeypatch.setattr(signals, "read", lambda: first)
    monkeypatch.setattr(ledger, "read", lambda: pd.DataFrame(columns=ledger.COLUMNS))
    assert any("No returns yet" in i.value for i in _page().info)


def test_page_compares_the_record_with_the_expected_range(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    data, wanted = _data(), _targets(_data()).loc["2014-01-28":"2014-03-31"]
    data = Signals(data.prices.loc[: wanted.index[-1]], data.regimes, data.episodes)
    path = tmp_path / "ledger.csv"
    path.write_text(ledger.extend(ledger.HEADER, _compute(wanted, data)), encoding="utf-8")
    rows = ledger.read(path)
    made: list[dict[str, Any]] = [
        {**_signal("2014-01-28"), "date": f"{d:%Y-%m-%d}"} for d in wanted.index.delete(10)
    ]
    planned = expected.load()
    monkeypatch.setattr(signals, "read", lambda: made)
    monkeypatch.setattr(ledger, "read", lambda: rows)
    app = _page()
    judged = next(t.value for t in app.table if "Predicted range" in t.value.columns)
    assert judged["Answer"].iloc[0] == f"in {252 - len(rows)} trading days"
    values = {m.label: m.value for m in app.metric}
    assert values["Days of live history"] == str(len(rows)) == str(len(wanted) - 2)
    assert values["Days away from XIC"] == str(
        int((rows["target_weights"] != '{"XIC.TO": 1.0}').sum())
    )
    assert values["Gap to rerun"].endswith("%")
    assert any("1 trading day has no signal file" in w.value for w in app.warning)
    assert any("says very little" in m.value for m in app.markdown)

    so_far = live_view.record(rows, made, CONFIG)
    gap = (rows["portfolio_return"] - rows["backtest_return"]).iloc[1:]
    assert so_far.tracking_error == pytest.approx(100 * gap.std() * np.sqrt(252))
    assert (
        so_far.tracking_error is not None and so_far.tracking_error < 0.01
    )  # nothing was revised, and opening costs do not count
    assert live_view.record(rows.iloc[:10], made, CONFIG).tracking_error is None
    assert "**outside**" in live_view.position(rows.assign(portfolio_cumulative=9.0), planned)
    short = replace(planned, path=planned.path.iloc[:10])
    assert "no longer be compared" in live_view.position(rows, short)
    for figure in (live_view.chart(rows, planned), live_view.against_xic(rows, planned)):
        assert all(len(trace.x) == len(rows) for trace in figure.data)

    def absent() -> expected.Expected:
        raise DataError("no expected range has been saved")

    monkeypatch.setattr(expected, "load", absent)
    assert any("no expected range" in e.value for e in _page().error)
    with pytest.raises(DataError, match="prepare_live"):
        monkeypatch.undo()
        expected.load(tmp_path)


def test_page_opens_with_the_prediction_and_its_limits() -> None:
    app = _page()
    order = [h.value for h in app.header]
    assert order.index("The predictions") < order.index("The record so far")
    said = " ".join(e.value for e in [*app.markdown, *app.info])
    assert "does not exist to show that the rule works" in said
    assert "fails 3 of 3 tests" in said
    assert "will track XIC within noise" in said
    assert "0.76 and 1.46 times as much as XIC" in said
    assert "17% a year" in said
    assert "not fully blind" in said
    assert "this prediction can hardly fail" in said
    assert "estimated chance of enough days away" in said


def _ledger(days: int, ratio: float, away: int) -> pd.DataFrame:
    weights = ['{"XEG.TO":0.5,"XMA.TO":0.5}'] * away + ['{"XIC.TO":1.0}'] * (days - away)
    return pd.DataFrame(
        {"target_weights": weights, "portfolio_cumulative": ratio, "benchmark_cumulative": 1.0}
    )


def test_prediction_is_judged_only_at_its_checkpoints() -> None:
    planned = expected.load()
    for ratio, away, answer in (
        (1.0, 100, "held up"),
        (1.5, 100, "did not hold up"),
        (0.7, 100, "did not hold up"),
        (1.0, 62, "not tested"),
        (1.0, 63, "held up"),
    ):
        table = live_view.judged(_ledger(756, ratio, away), planned, CONFIG)
        assert table["Answer"].tolist() == [answer] * 3
    early = live_view.judged(_ledger(251, 1.0, 100), planned, CONFIG)["Answer"].tolist()
    assert early == ["in 1 trading day", "in 253 trading days", "in 505 trading days"]


def _days(count: int, away: int, gap: float) -> pd.DataFrame:
    """Away days come first, each `gap` ahead of XIC or behind it, in turn."""
    signs = np.where(np.arange(count) % 2, 1, -1) * gap
    return _ledger(count, 1.0, away).assign(
        date=pd.bdate_range("2027-01-04", periods=count),
        portfolio_return=np.where(np.arange(count) < away, signs, 0.0),
        benchmark_return=0.0,
    )


def test_signal_path_is_judged_once_and_only_with_enough_signals() -> None:
    planned = expected.load()
    path = planned.sharper["signal_path"]
    assert path["judged_on_day"] == 756  # by the rule fixed before it was computed
    for away, signed, answer in (
        (200, 756, "held up"),
        (0, 756, "did not hold up"),  # a regime that is stuck off
        (756, 756, "did not hold up"),  # or stuck on
        (200, 670, "not tested"),
    ):
        rows = _days(800, away, 0.01)
        made = [{"date": f"{d:%Y-%m-%d}"} for d in rows["date"].iloc[:signed]]
        assert live_view.path_answer(rows, made, planned, CONFIG)["Answer"] == answer
    early = live_view.path_answer(_days(700, 0, 0.0), [], planned, CONFIG)
    assert early["Answer"] == "in 56 trading days"


def test_tracking_error_is_judged_at_the_first_day_with_enough_days_away() -> None:
    planned = expected.load()
    usual = 0.15 / np.sqrt(252)
    for count, away, gap, answer in (
        (252, 100, usual, "held up"),
        (252, 100, 3 * usual, "did not hold up"),
        (252, 100, usual / 4, "did not hold up"),
        (252, 62, usual, "in 252 trading days"),  # wait for day 504
        (756, 62, usual, "not tested"),
        (251, 100, usual, "in 1 trading day"),
    ):
        found = live_view.error_answer(_days(count, away, gap), planned, CONFIG)
        assert found["Answer"] == answer
    # The interval follows the live share of days away, so the two predictions stay apart.
    found = live_view.error_answer(_days(252, 126, usual), planned, CONFIG)
    assert found["Live so far"] == f"{15 * np.sqrt(0.5):.1f}% a year"
    chosen = planned.sharper["tracking_error"]["ranges"][1]
    assert found["Predicted"].startswith(f"{chosen['low'] * np.sqrt(0.5):.1f}% to")


def test_page_never_writes_to_the_live_folder() -> None:
    before = {p: p.read_bytes() for p in (ROOT / "live").rglob("*") if p.is_file()}
    _page()
    assert before == {p: p.read_bytes() for p in (ROOT / "live").rglob("*") if p.is_file()}
