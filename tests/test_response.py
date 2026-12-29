import socket
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from synthetic import CONFIG, macro, prices

from canmacro.app.components import charts, display, session
from canmacro.config import ROOT
from canmacro.data import DataError
from canmacro.features import response, study
from canmacro.validation import registry
from canmacro.validation.bootstrap import Interval

APP = ROOT / "src" / "canmacro" / "app"
MONTHS = pd.period_range("2000-01", "2019-12", freq="M")
STARTS = pd.DatetimeIndex(MONTHS.to_timestamp()) + pd.Timedelta(days=9)


def _measure(gap: float, count: int = 120, noise: float = 1.0) -> response.Response:
    rng = np.random.default_rng(2)
    starts = STARTS[np.sort(rng.choice(len(STARTS), count, replace=False))]
    benchmark = pd.Series(rng.normal(0.5, 3, count), index=starts)
    sector = benchmark + gap + rng.normal(0, noise, count)
    return response.measure(sector, benchmark, MONTHS, 1, 1, 2000, 42)


def test_returns_start_after_the_signal_day() -> None:
    days = pd.bdate_range("2020-01-01", "2020-06-30")
    price = pd.DataFrame({"X": 100.0}, index=days)
    signal = pd.Timestamp("2020-02-03")
    price.loc[price.index >= signal, "X"] = 150.0  # the jump happens on the signal day itself
    price.loc[price.index > "2020-03-03", "X"] = 300.0  # and another just after the window
    assert response.forward_returns(price, pd.DatetimeIndex([signal]), 1)["X"].tolist() == [0.0]


def test_unfinished_windows_are_dropped() -> None:
    price = prices("2016-12-30")
    starts = pd.DatetimeIndex(["2016-10-03", "2016-12-15"])
    assert response.forward_returns(price, starts, 1).index.tolist() == [starts[0]]
    ends = pd.DatetimeIndex(["2016-10-31", "2016-11-30", "2016-12-30"])
    monthly = response.next_month_returns(price, ends)
    assert monthly.index.tolist() == ends[:2].tolist()
    expected = 100 * (price["XIC.TO"][ends[1]] / price["XIC.TO"][ends[0]] - 1)
    assert monthly["XIC.TO"].iloc[0] == pytest.approx(expected)


def test_a_real_effect_is_found_and_no_effect_is_labelled_exactly() -> None:
    real = _measure(1.0)
    assert real.verdict == "above zero in this sample"
    assert _measure(-1.0).verdict == "below zero in this sample"
    nothing = _measure(0.0)
    assert nothing.verdict == "not distinguishable from zero in this sample"
    assert real.excess.interval is not None
    assert real.excess.interval.spans(1.0)
    assert response.distinguishable([real, nothing]) == (1, 2)


def test_same_seed_gives_the_same_answer() -> None:
    assert _measure(0.3) == _measure(0.3)


def test_detectable_difference_shrinks_with_more_months() -> None:
    few, many = _measure(0, 30), _measure(0, 200)
    assert few.detectable is not None
    assert many.detectable is not None
    # Theory: (1.97 + 0.84) standard errors, each 1 / sqrt(200).
    assert many.detectable == pytest.approx(2.81 / np.sqrt(200), rel=0.15)
    assert few.detectable > 2 * many.detectable


def test_a_handful_of_episodes_gets_no_interval() -> None:
    few = _measure(5.0, count=4)
    assert few.verdict == "too few separate episodes for an interval"
    assert few.detectable is None


def test_unanimous_outcomes_do_not_claim_certainty() -> None:
    everyone = _measure(50.0, count=20)
    assert everyone.hit_rate.value == 100
    assert everyone.hit_rate.interval is None


def test_overlapping_windows_are_not_counted_as_separate() -> None:
    starts = pd.DatetimeIndex(["2020-01-10", "2020-02-10", "2020-04-10", "2020-04-20"])
    assert response.separate_windows(starts, 1) == 3
    assert response.separate_windows(starts, 3) == 2


def _with(value: float, low: float, high: float, base: response.Response) -> response.Response:
    estimate = response.Estimate(value, Interval(low, high, 1.0))
    return response.Response(**{**vars(base), "excess": estimate})


def test_panel_stability_rule() -> None:
    base = _measure(0.0)
    ours = _with(1.0, 0.5, 1.5, base)
    assert response.stability(ours, _with(1.2, 0.2, 2.2, base)) == ("yes", "")
    answer, reason = response.stability(ours, _with(-0.1, -2, 2, base))
    assert (answer, reason) == ("no", "unstable across sample windows: the sign differs")
    answer, reason = response.stability(ours, _with(3.0, 0.1, 6, base))
    assert (answer, reason) == ("no", "unstable across sample windows: the size differs materially")
    assert response.stability(None, ours)[0] == "not comparable"
    assert response.stability(ours, _measure(1.0, count=3))[0] == "not comparable"


def test_observations_must_fall_inside_the_sample() -> None:
    outside = pd.Series([1.0], index=pd.DatetimeIndex(["1990-01-01"]))
    with pytest.raises(ValueError, match="outside the months"):
        response.measure(outside, outside, MONTHS, 1, 1, 10, 42)
    with pytest.raises(ValueError, match="no observations"):
        response.measure(outside.iloc[:0], outside.iloc[:0], MONTHS, 1, 1, 10, 42)


@pytest.fixture(scope="module")
def synthetic_study() -> study.Study:
    return study.run(CONFIG, macro(), prices(), 200)


def test_study_covers_both_panels_and_survives_saving(
    synthetic_study: study.Study, tmp_path: Path
) -> None:
    study.save(synthetic_study, tmp_path)
    loaded = study.load(tmp_path)
    for name in study.TABLES:
        ours, theirs = getattr(synthetic_study, name), getattr(loaded, name)
        assert len(ours) == len(theirs)
        assert list(ours.columns) == list(theirs.columns)
    found = loaded.regime_response
    assert set(found["panel"]) == {"primary", "secondary"}
    assert set(found["stable"]) <= {"yes", "no", "not comparable"}
    assert "XUT.TO" not in set(found[found["panel"] == "primary"]["sector"])
    months = synthetic_study.counts.groupby("panel")["months"].sum()
    # From December 2005 and January 2012 to November 2016, the last month with a next one.
    assert months.to_dict() == {"primary": 132, "secondary": 59}
    assert loaded.meta == synthetic_study.meta
    assert len(loaded.joint_tests) == 12  # two tests, two panels, three runs


def test_study_repeats_exactly_and_the_hash_follows_the_data(synthetic_study: study.Study) -> None:
    again = study.run(CONFIG, macro(), prices(), 200)
    pd.testing.assert_frame_equal(again.event_response, synthetic_study.event_response)
    assert again.meta["input_hash"] == synthetic_study.meta["input_hash"]
    assert study.input_hash(macro(seed=8), prices()) != again.meta["input_hash"]


def test_study_refuses_gaps_and_missing_results(tmp_path: Path) -> None:
    broken = prices()
    broken.loc["2013-05-06", "XFN.TO"] = np.nan
    with pytest.raises(DataError, match="missing prices"):
        study.run(CONFIG, macro(), broken, 50)
    with pytest.raises(DataError, match="run_study"):
        study.load(tmp_path / "nothing")


def test_every_mean_is_shown_with_its_interval_count_and_verdict(
    synthetic_study: study.Study,
) -> None:
    names = display.sector_names(CONFIG)
    labels = {r.id: r.label for r in CONFIG.regimes.regimes}
    shown = display.headline(synthetic_study.regime_response, names, labels)
    assert {"Primary: n", "Secondary: n", "Stable across panels"} <= set(shown.columns)
    for cell in shown["Secondary: excess return"]:
        assert " to " in cell or "no interval" in cell
    spread = display.dispersion(synthetic_study.event_response, names, _event_names())
    assert spread.notna().all(axis=None)


def test_null_result_is_stated_with_what_could_have_been_detected(
    synthetic_study: study.Study,
) -> None:
    found = synthetic_study.regime_response
    said = display.null_statement(found, synthetic_study.robustness, "regime")
    smallest = found[found["panel"] == "primary"]["detectable"].min()
    yearly = 100 * ((1 + smallest / 100) ** 12 - 1)
    assert f"{smallest:.2f}% a month ({yearly:.0f}% a year)" in said
    assert "effects of a plausible magnitude are undetectable" in said
    assert "not evidence that the regime has no effect" in said
    assert display.gap_text(3.0, 12) == "3.00% a year"
    assert display.gap_text(2.0, 6) == "2.00% over 6 months (4% a year)"


def test_raw_and_effective_counts_are_shown_for_every_event_and_horizon(
    synthetic_study: study.Study,
) -> None:
    events = synthetic_study.event_response
    counts = display.effective_counts(events, _event_names())
    assert len(counts) == len(events.drop_duplicates(["id", "horizon_months"]))
    assert (counts["Primary: effective"] <= counts["Primary: raw"]).all()
    assert (counts["Primary: effective"] < counts["Primary: raw"]).any()
    shown = display.headline(events, display.sector_names(CONFIG), _event_names())
    assert shown["Primary: raw / effective n"].str.contains(r"^\d+ / \d+|^0$").all()


def test_baseline_check_compares_the_same_months(synthetic_study: study.Study) -> None:
    table = synthetic_study.robustness
    assert set(table["check"]) == {study.CHECK, study.NEXT}
    table = table[(table["check"] == study.CHECK) & (table["sector"] == "XFN.TO")]
    totals = table.groupby("panel")[["main_count", "check_count"]].sum()
    assert (totals["main_count"] == totals["check_count"]).all()
    moved = synthetic_study.meta["baseline_check"]
    assert isinstance(moved, dict)
    assert moved["primary"]["months_moved"] > 0


def test_next_close_check_starts_and_ends_one_day_later(synthetic_study: study.Study) -> None:
    table = synthetic_study.robustness
    late = table[(table["check"] == study.NEXT) & (table["kind"] == "event")]
    row = late[(late["id"] == "oil_surge") & (late["horizon_months"] == 1)].iloc[0]
    price = prices()
    dates = pd.to_datetime(synthetic_study.episodes.query("id == 'oil_surge'")["date"])
    start = price.index[price.index >= pd.Timestamp(CONFIG.sectors.panels.primary.start)][0]
    found = []
    for day in dates[dates >= start]:
        end = day + pd.DateOffset(months=1)
        if end > price.index[-2]:
            continue
        bought = price.index.searchsorted(day, side="right")
        sold = price.index.searchsorted(end, side="right")
        gain = 100 * (price.iloc[sold] / price.iloc[bought] - 1)
        found.append(gain[row["sector"]] - gain["XIC.TO"])
    assert row["panel"] == "primary"
    assert row["check_count"] == len(found)
    assert row["check_excess"] == pytest.approx(np.mean(found))


def _event_names() -> dict[str, str]:
    return {e.id: e.name for e in CONFIG.events.events}


@pytest.mark.parametrize("page", ["main.py", *sorted(p.name for p in (APP / "pages").glob("*.py"))])
def test_pages_render_offline_with_the_disclaimer(
    page: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    connect = socket.socket.connect

    def local_only(self: socket.socket, address: tuple[str, int]) -> None:
        if address[0] != "127.0.0.1":  # Windows event loops open a local connection
            pytest.fail(f"a page contacted {address}")
        connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", local_only)
    path = APP / page if page == "main.py" else APP / "pages" / page
    app = AppTest.from_file(str(path), default_timeout=60).run()
    assert not app.exception
    assert "Not investment advice" in app.warning[0].value
    assert "Not investment advice" in app.caption[-1].value


def test_lab_page_counts_session_trials_apart_and_never_saves_them() -> None:
    before = registry.PATH.read_bytes()
    app = AppTest.from_file(str(APP / "pages" / "3_strategy_lab.py"), default_timeout=60).run()
    canonical = str(len(registry.read()))
    trend = registry.family(CONFIG.validation.trend.family).count
    assert any(f"{trend} for XIC above its average" in c.value for c in app.caption)
    assert [m.value for m in app.metric] == [canonical, "0"]
    assert any("raises the bar" in w.value for w in app.warning)
    assert not any("N with this session" in t.value for t in app.table)

    app.session_state[session.KEY] = {k: {"panel": "primary"} for k in "abc"}
    app.run()
    assert not app.exception
    assert [m.value for m in app.metric] == [canonical, "3"]
    shown = next(t.value for t in app.table if "N with this session" in t.value)
    assert (shown["Trials (N)"] == str(trend)).all()
    assert (shown["N with this session"] == f"{trend + 3} (not persisted)").all()
    assert registry.PATH.read_bytes() == before


def test_session_counter_ignores_repeats_and_registered_trials() -> None:
    def script() -> None:
        import json

        import streamlit as st

        from canmacro.app.components import session
        from canmacro.validation import registry

        def trial(settings: dict[str, object]) -> registry.Trial:
            return registry.Trial("xic_trend", settings, 0, 0, 0, "2026-01-01", 0)

        session.note_trial(trial({"new": 1}))
        session.note_trial(trial({"new": 1}))
        session.note_trial(trial(json.loads(registry.read()["parameters"].iloc[0])))
        st.write(str(session.count()))

    app = AppTest.from_function(script, default_timeout=60).run()
    assert not app.exception
    assert app.markdown[0].value == "1"


def test_event_page_shows_the_label_and_small_sample_note() -> None:
    app = AppTest.from_file(str(APP / "pages" / "2_sector_response.py"), default_timeout=60).run()
    app.radio[0].set_value("Events").run()
    app.selectbox[0].set_value("gz_spread_widens").run()
    assert not app.exception
    assert any("13 episodes" in w.value for w in app.warning)
    table = app.table[0].value
    assert "Stable across panels" in table
    assert (
        table["Primary: result"].str.contains("not distinguishable from zero in this sample").any()
    )


def test_timeline_spells_cover_every_month_once(synthetic_study: study.Study) -> None:
    held = charts.spells(synthetic_study.months)
    assert held["months"].sum() == len(synthetic_study.months)
    assert (held["end"].iloc[:-1].to_numpy() == held["start"].iloc[1:].to_numpy()).all()
    assert (held["regime"] != held["regime"].shift()).all()
