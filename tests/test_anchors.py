from pathlib import Path

import pandas as pd

from canmacro.config import load_config
from canmacro.data import anchors
from canmacro.data.report import table, write_section

ANNOUNCED = load_config().announcements


def _policy() -> pd.Series:
    """A policy rate that moves only when announced, with 2022 moves shown a day later."""
    steps = {"2000-12-05": 5.75, "2001-09-17": 3.5, "2008-10-08": 1.75, "2020-03-27": 0.25}
    steps |= {"2022-03-03": 0.5, "2023-07-13": 5.0}
    days = pd.bdate_range("2000-12-05", "2024-01-01")
    changes = pd.Series(steps.values(), index=pd.to_datetime(list(steps)))
    return changes.reindex(days).ffill()


def _spread(shift: float = 0) -> pd.Series:
    months = pd.date_range("1973-01-01", "2022-12-01", freq="MS")
    series = pd.Series(1.0, index=months)
    series["2008-11-01"], series["2020-03-01"] = 7.8 + shift, 3.8 + shift
    return series


def failures(series: dict[str, pd.Series], name: str) -> int:
    return sum(
        not r.passed for r in anchors.check_all(series, ANNOUNCED) if r.series.startswith(name)
    )


def test_policy_rate_rejects_a_daily_varying_rate_and_the_bank_rate() -> None:
    good = _policy()
    assert failures({"boc_policy_rate": good}, "boc") == 0
    noisy = good + pd.Series(range(len(good)), index=good.index) % 2 * 0.01
    assert failures({"boc_policy_rate": noisy}, "boc") >= 1
    assert failures({"boc_policy_rate": good + 0.25}, "boc") == 2


def test_policy_rate_rejects_one_change_on_an_ordinary_day() -> None:
    stray = _policy()
    stray.loc["2005-06-15":"2005-06-20"] = 9.0
    result = anchors.check_all({"boc_policy_rate": stray}, ANNOUNCED)[0]
    assert not result.passed
    assert "2005-06-15" in result.observed


def test_every_year_since_2001_has_eight_scheduled_dates() -> None:
    fixed = [d for year in ANNOUNCED.scheduled for d in year]
    assert fixed[0].isoformat() == "2000-12-05"
    counts = pd.Series(fixed).map(lambda d: d.year).value_counts()
    assert (counts.drop(2000) == 8).all()
    assert [m.date.isoformat() for m in ANNOUNCED.inter_meeting] == [
        "2001-09-17",
        "2008-10-08",
        "2020-03-13",
        "2020-03-27",
    ]


def test_shape_anchors_survive_revisions_but_not_wrong_data() -> None:
    assert failures({"gz_spread": _spread()}, "gz") == 0
    assert failures({"gz_spread": _spread(0.26)}, "gz") == 0
    assert failures({"gz_spread": _spread() * 100}, "gz") == 2
    gap = _spread().drop(pd.Timestamp("1990-05-01"))
    assert failures({"gz_spread": gap}, "gz") == 1


def test_swapped_yields_and_inverted_currency_fail() -> None:
    days = pd.bdate_range("2023-01-01", "2024-12-31")
    two, ten = pd.Series(4.5, index=days), pd.Series(3.5, index=days)
    assert failures({"goc_2y": two, "goc_10y": ten}, "goc") == 0
    assert failures({"goc_2y": ten, "goc_10y": two}, "goc") == 2
    assert failures({"usdcad": pd.Series(1.35, index=days)}, "usdcad") == 0
    assert failures({"usdcad": pd.Series(0.74, index=days)}, "usdcad") == 1


def test_cpi_wti_unemployment() -> None:
    months = pd.date_range("1990-01-01", "2024-12-01", freq="MS")
    cpi = pd.Series(120.0, index=months)
    cpi["2022-06-01"] = 120 * 1.081
    assert failures({"cpi": cpi}, "cpi") == 0
    assert failures({"cpi": cpi.pct_change(12) * 100}, "cpi") == 2
    crude = pd.Series([18.31, -36.98], index=pd.to_datetime(["2020-04-17", "2020-04-20"]))
    assert failures({"wti": crude}, "wti") == 0
    assert failures({"wti": crude.abs()}, "wti") == 1
    jobless = pd.Series(6.0, index=months)
    jobless["2020-05-01"] = 14.2
    assert failures({"unemployment_rate": jobless}, "unemp") == 0


def test_missing_series_fail_rather_than_vanish() -> None:
    results = anchors.check_all({}, ANNOUNCED)
    assert len(results) == len(anchors.CHECKS) + 1
    assert not any(r.passed for r in results)


def test_report_sections_replace_only_themselves(tmp_path: Path) -> None:
    path = tmp_path / "r.md"
    path.write_text("# Title\n", encoding="utf-8")
    write_section(path, "a", "one")
    write_section(path, "b", table(["x"], [["p|q"]]))
    write_section(path, "a", "two")
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Title")
    assert "one" not in text and "two" in text and "p\\|q" in text
