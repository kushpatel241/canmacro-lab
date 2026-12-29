import logging
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from canmacro.config import SeriesSpec, load_config
from canmacro.data import DataError, cache, loaders, vintages

EBP = (Path(__file__).parent / "fixtures" / "frb" / "ebp_excerpt.csv").read_bytes()
REVISED = EBP.replace(b"1973-01-01,1.13", b"1973-01-01,1.14")
SPECS = load_config().series.series


def test_archive_is_verbatim_and_append_only(tmp_path: Path) -> None:
    first = vintages.archive(EBP, date(2026, 12, 28), tmp_path, "csv")
    assert first.name == "2026-12-28.csv"
    assert vintages.archive(EBP, date(2026, 12, 29), tmp_path, "csv") == first
    with pytest.raises(DataError, match="Refusing"):
        vintages.archive(REVISED, date(2026, 12, 28), tmp_path, "csv")
    assert first.read_bytes() == EBP
    assert vintages.archive(REVISED, date(2027, 1, 8), tmp_path, "csv").read_bytes() == REVISED


def test_loader_never_sees_a_later_vintage(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    vintages.archive(EBP, date(2026, 12, 28), tmp_path / "ebp", "csv")
    vintages.archive(REVISED, date(2027, 1, 8), tmp_path / "ebp", "csv")
    spec = SPECS["gz_spread"]
    with caplog.at_level(logging.WARNING):
        before = loaders.load("gz_spread", spec, date(2027, 1, 7), root=tmp_path)
    after = loaders.load("gz_spread", spec, date(2027, 1, 8), root=tmp_path)
    assert before.iloc[0] == pytest.approx(1.1307714)
    assert after.iloc[0] == pytest.approx(1.1407714)
    assert "gz_spread revises retroactively" in caplog.text
    with pytest.raises(DataError, match="No ebp vintage"):
        loaders.load("gz_spread", spec, date(2026, 12, 27), root=tmp_path)


def test_refresh_never_archives_a_bad_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = loaders.VINTAGE_SOURCES["frb"]

    def serve(content: bytes) -> None:
        replacement = loaders.VintageSource(lambda _: content, source.parse, source.suffix)
        monkeypatch.setitem(loaders.VINTAGE_SOURCES, "frb", replacement)

    serve(b"<html>maintenance</html>")
    with pytest.raises(DataError):
        loaders.refresh_vintage(SPECS["ebp"], date(2026, 12, 28), tmp_path)
    assert not list(tmp_path.rglob("*.csv"))
    serve(EBP)
    assert loaders.refresh_vintage(SPECS["ebp"], date(2026, 12, 28), tmp_path).exists()


def test_unrestated_series_use_the_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    observed = pd.Series([1.3, 1.4], index=pd.to_datetime(["2026-12-23", "2026-12-24"]))
    monkeypatch.setitem(loaders.OBSERVATIONS, "boc", lambda _: observed)
    spec = SPECS["usdcad"].model_copy(update={"history": None})
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(cache.get_or_fetch, "__defaults__", (tmp_path,))
    with caplog.at_level(logging.WARNING):
        series = loaders.load("usdcad", spec, date(2026, 12, 23))
    assert series.tolist() == [1.3]
    assert "no revision policy found" in caplog.text


def test_older_history_is_joined_and_weekend_zeros_dropped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    noon = pd.Series(
        [1.34, 0.0, 0.0, 1.35, 9.0],
        index=pd.to_datetime(
            ["2016-12-30", "2016-12-31", "2017-01-01", "2017-01-02", "2017-01-03"]
        ),
    )
    average = pd.Series([1.36, 1.37], index=pd.to_datetime(["2017-01-03", "2017-01-04"]))
    monkeypatch.setitem(loaders.OBSERVATIONS, "statcan", lambda _: noon)
    monkeypatch.setitem(loaders.OBSERVATIONS, "boc", lambda _: average)
    monkeypatch.setattr(cache.get_or_fetch, "__defaults__", (tmp_path,))
    series = loaders.load("usdcad", SPECS["usdcad"], date(2026, 12, 28))
    assert series.tolist() == [1.34, 1.35, 1.36, 1.37]


def test_unverified_series_are_refused() -> None:
    spec: SeriesSpec = SPECS["wti"].model_copy(update={"resolved_id": None})
    with pytest.raises(ValueError, match="No verified series ID"):
        loaders.load("wti", spec, date(2026, 12, 28))


@pytest.mark.parametrize("name", ["unemployment_rate", "gz_spread", "ebp"])
def test_committed_vintages_load(name: str) -> None:
    assert len(loaders.load(name, SPECS[name], date(2026, 12, 28))) > 600
