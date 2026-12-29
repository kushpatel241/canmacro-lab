import pandas as pd
import pytest

from canmacro.data import DataError, calendar

# TSX days around 2026-07-01 (Canada Day, closed) and 2026-07-03 (US holiday, open).
TSX = pd.DatetimeIndex(
    ["2026-06-29", "2026-06-30", "2026-07-02", "2026-07-03", "2026-07-06", "2026-07-07"]
)
US = pd.DatetimeIndex(
    ["2026-06-29", "2026-06-30", "2026-07-01", "2026-07-02", "2026-07-06", "2026-07-07"]
)


def test_daily_alignment_matches_the_benchmark_exactly() -> None:
    benchmark = pd.Series(range(1, 7), index=TSX, dtype=float, name="XIC.TO")
    other = pd.Series([10.0, 11, 12, 13, 14, 15], index=US, name="wti")
    days = calendar.master_calendar(benchmark)
    frame = pd.DataFrame({s.name: calendar.align_daily(s, days) for s in (benchmark, other)})
    assert frame.index.equals(TSX)
    returns = frame.pct_change().iloc[1:]
    assert not returns.isna().any(axis=None)
    # July 3 repeats July 2, and July 2 uses its own value rather than July 1's.
    assert frame["wti"].tolist() == [10, 11, 13, 13, 14, 15]


def test_long_gaps_raise() -> None:
    days = pd.bdate_range("2026-01-05", periods=10)
    three = pd.Series(1.0, index=days.delete([3, 4, 5]), name="x")
    assert len(calendar.align_daily(three, days)) == 10
    four = pd.Series(1.0, index=days.delete([3, 4, 5, 6]), name="x")
    with pytest.raises(DataError, match="4 consecutive fills"):
        calendar.align_daily(four, days)
    ended = pd.Series(1.0, index=days[:5], name="x")
    with pytest.raises(DataError, match="consecutive fills"):
        calendar.align_daily(ended, days)


def test_monthly_values_wait_for_their_release() -> None:
    days = pd.bdate_range("2026-01-01", "2026-04-30")
    months = pd.date_range("2025-11-01", "2026-03-01", freq="MS")
    series = pd.Series([11.0, 12, 1, 2, 3], index=months, name="cpi")
    known = calendar.available_from(series, 30, monthly=True)
    assert known.index[1] == pd.Timestamp("2026-01-30")
    aligned = calendar.align_monthly(known, days)
    # January's figure is out on March 2, so February still sees December's.
    assert aligned.tolist() == [12, 12, 2, 3]


def test_missed_monthly_release_raises() -> None:
    days = pd.bdate_range("2026-01-01", "2026-04-30")
    series = pd.Series([1.0], index=[pd.Timestamp("2026-01-15")], name="cpi")
    with pytest.raises(DataError, match="no release within 45 days"):
        calendar.align_monthly(series, days)
