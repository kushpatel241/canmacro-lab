import numpy as np
import pandas as pd
import pytest
from synthetic import CONFIG, macro, prices

from canmacro.config import EventRule
from canmacro.data import DataError
from canmacro.features import events, regimes

SPECS = CONFIG.series.series
EVENTS = {e.id: e for e in CONFIG.events.events}


def days_to(last: str) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(prices(last).index)


def test_later_data_never_changes_an_earlier_regime() -> None:
    whole = regimes.classify(CONFIG.regimes, macro(), SPECS, days_to("2016-12-30"))
    for cut in ("2012-05-31", "2014-08-15"):
        early = regimes.classify(CONFIG.regimes, macro(cut), SPECS, days_to(cut))
        pd.testing.assert_frame_equal(early, whole.loc[early.index])


def test_later_data_never_changes_an_earlier_event() -> None:
    cut = "2013-06-28"
    for event in EVENTS.values():
        whole = events.detect(event, CONFIG.events, macro(), SPECS, days_to("2016-12-30"))
        early = events.detect(event, CONFIG.events, macro(cut), SPECS, days_to(cut))
        assert early.tolist() == whole[whole <= pd.Timestamp(cut)].tolist(), event.id
        assert len(whole), event.id


def test_a_release_is_invisible_until_its_publication_lag_has_passed() -> None:
    data, days = macro(), days_to("2016-12-30")
    before = regimes.classify(CONFIG.regimes, data, SPECS, days)["inflation"]
    data["cpi"] = data["cpi"].copy()
    data["cpi"].loc["2014-06-01"] *= 1.05
    after = regimes.classify(CONFIG.regimes, data, SPECS, days)["inflation"]
    # June's index is published 30 days after June ends, so July's reading is the first to move.
    assert (after - before).abs().gt(1e-9).idxmax() == pd.Timestamp("2014-07-31")


def test_scores_need_the_full_history_and_fix_the_quadrant() -> None:
    found = regimes.classify(CONFIG.regimes, macro(), SPECS, days_to("2016-12-30"))
    assert found.index[0] == pd.Timestamp("2005-12-30")  # 60 months from January 2001
    signs = {r.id: (r.growth, r.inflation) for r in CONFIG.regimes.regimes}
    for _, row in found.iterrows():
        growth, inflation = signs[row["regime"]]
        assert (row["growth"] > 0) == (growth > 0)
        assert (row["inflation"] > 0) == (inflation > 0)
    assert found["regime"].nunique() == 4
    assert 0 < found["curve_inverted"].mean() < 1


def test_expanding_zscore_uses_only_the_past() -> None:
    values = pd.Series([1.0, 2.0, 3.0, 10.0])
    found = regimes.expanding_zscore(values, 3)
    assert found.isna().tolist() == [True, True, False, False]
    assert found[2] == pytest.approx(1.0)
    assert found[3] == pytest.approx((10 - 4) / np.std([1, 2, 3, 10], ddof=1))


def test_unfinished_month_is_left_out() -> None:
    assert regimes.complete_month_ends(days_to("2014-08-15"))[-1] == pd.Timestamp("2014-07-31")
    assert regimes.complete_month_ends(days_to("2014-08-29"))[-1] == pd.Timestamp("2014-08-29")


def test_a_missing_month_is_an_error() -> None:
    data = macro()
    data["cpi"] = data["cpi"].drop(pd.Timestamp("2010-03-01"))
    with pytest.raises(DataError, match="a month is missing"):
        regimes.classify(CONFIG.regimes, data, SPECS, days_to("2016-12-30"))


def test_dwell_waits_for_a_regime_to_persist() -> None:
    raw = pd.Series(list("AABAABBBA"))
    assert regimes.apply_dwell(raw, 1).tolist() == list("AABAABBBA")
    assert regimes.apply_dwell(raw, 2).tolist() == list("AAAAAABBB")
    assert regimes.transitions_per_year(pd.Series(list("ABBBBBBBBBBBB"))) == 1


def test_a_flickering_condition_counts_once() -> None:
    days = pd.bdate_range("2020-01-01", periods=60)
    condition = pd.Series(False, index=days)
    condition.iloc[[25, 27, 30]] = True  # flickers after 25 quiet days
    condition.iloc[52] = True  # 21 quiet days later
    assert events.episode_starts(condition, 20).tolist() == [days[25], days[52]]
    assert len(events.episode_starts(condition, 1)) == 4


def test_a_condition_already_true_at_the_start_is_not_an_episode() -> None:
    condition = pd.Series([True] * 30, index=pd.bdate_range("2020-01-01", periods=30))
    assert len(events.episode_starts(condition, 20)) == 0


def test_negative_oil_prices_do_not_create_a_percentage_change() -> None:
    days = pd.bdate_range("2020-01-01", periods=80)
    oil = pd.Series(30.0, index=days)
    oil.iloc[40] = -37.0
    rule = EventRule(
        kind="pct_change_below", series="wti", threshold=-10, window=20, window_unit="trading_days"
    )
    condition = events._condition(rule, oil)
    assert condition[condition].index.tolist() == [days[40]]  # not day 60, measured from -37


def test_every_rate_change_is_an_event_on_the_day_it_appears() -> None:
    data, days = macro(), days_to("2016-12-30")
    moves = data["boc_policy_rate"].loc["2001-02-22":].diff()
    raised = events.detect(EVENTS["boc_hike"], CONFIG.events, data, SPECS, days)
    lowered = events.detect(EVENTS["boc_cut"], CONFIG.events, data, SPECS, days)
    assert raised.tolist() == moves.index[moves > 0].tolist()
    assert lowered.tolist() == moves.index[moves < 0].tolist()


def test_monthly_events_are_dated_to_the_release() -> None:
    data = macro()
    months = data["cpi"].index
    growth = np.where((months >= "2010-05-01") & (months < "2011-05-01"), 0.004, 0.001)
    data["cpi"] = pd.Series(100 * np.exp(growth.cumsum()), index=months, name="cpi")
    yearly = regimes.year_over_year(data["cpi"])
    first = pd.Timestamp(str(yearly.loc["2010":].gt(3).idxmax()))
    found = events.detect(EVENTS["cpi_above_3"], CONFIG.events, data, SPECS, days_to("2016-12-30"))
    known = first + pd.offsets.MonthEnd(0) + pd.Timedelta(days=30)
    assert len(found) == 1
    assert found[0] == pd.offsets.BDay().rollforward(known)
