import numpy as np
import pandas as pd
import pytest

from canmacro.config import History, load_config
from canmacro.data import DataError, anchors, splice

SPECS = load_config().series.series


def _history(name: str) -> History:
    history = SPECS[name].history
    assert history is not None
    return history


USDCAD, POLICY = _history("usdcad"), _history("boc_policy_rate")


def _pair(level_shift: float = 0.0, step: float = 0.0) -> tuple[pd.Series, pd.Series]:
    """Two noisy measures of one exchange rate that overlap from January to April 2017."""
    rng = np.random.default_rng(42)
    days = pd.bdate_range("2015-01-01", "2018-12-31")
    moves = rng.normal(0, 0.006, len(days))
    moves[days.get_loc(pd.Timestamp("2017-01-03"))] = step
    truth = pd.Series(1.3 * np.exp(moves.cumsum()), index=days)
    older = truth.loc[:"2017-04-28"] * np.exp(rng.normal(0, 0.001, len(truth.loc[:"2017-04-28"])))
    return older.rename("usdcad"), (truth.loc["2017-01-03":] * (1 + level_shift)).rename("usdcad")


def _passes(older: pd.Series, newer: pd.Series) -> list[bool]:
    seam = splice.seam(older, newer, USDCAD)
    return [r.passed for r in anchors.check_seam("usdcad", USDCAD, seam)]


def test_join_takes_each_side_from_its_own_source_unscaled() -> None:
    older, newer = _pair()
    joined = splice.join(older, newer, USDCAD)
    assert joined.index.is_monotonic_increasing and joined.index.is_unique
    assert joined["2016-12-30"] == older["2016-12-30"]
    assert joined["2017-01-03"] == newer["2017-01-03"]


def test_seam_passes_when_the_methods_agree() -> None:
    assert _passes(*_pair()) == [True, True]


def test_seam_catches_a_level_break() -> None:
    assert _passes(*_pair(level_shift=0.005))[0] is False
    # An inverted quote (USD per CAD) is the classic mistake.
    older, newer = _pair()
    assert _passes(older, 1 / newer) == [False, False]


def test_seam_catches_a_jump_on_the_join_date() -> None:
    assert _passes(*_pair(step=0.03)) == [True, False]


def test_same_series_must_agree_on_every_shared_day() -> None:
    days = pd.bdate_range("2009-01-01", "2010-12-31")
    older = pd.Series(1.0, index=days)
    newer = older.loc["2009-04-21":].copy()
    good = splice.seam(older, newer, POLICY)
    assert all(r.passed for r in anchors.check_seam("p", POLICY, good))
    newer.iloc[5] = 1.25
    bad = splice.seam(older, newer, POLICY)
    assert not any(r.passed for r in anchors.check_seam("p", POLICY, bad))


def test_weekday_zero_is_an_error_not_a_gap() -> None:
    friday_to_sunday = pd.date_range("2016-12-30", periods=3)
    series = pd.Series([1.3, 0.0, 0.0], index=friday_to_sunday, name="usdcad")
    assert splice.clean(series, True).tolist() == [1.3]
    assert len(splice.clean(series, False)) == 3
    with pytest.raises(DataError, match="weekday"):
        splice.clean(pd.Series([0.0], index=friday_to_sunday[:1], name="usdcad"), True)


def test_series_that_do_not_overlap_cannot_be_joined() -> None:
    older, newer = _pair()
    with pytest.raises(DataError, match="do not overlap"):
        splice.join(older.loc[:"2016-06-30"], newer, USDCAD)
