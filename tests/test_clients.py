"""Clients, against trimmed recordings of real responses (except EIA, noted below)."""

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from canmacro.data import DataError, boc, eia, frb, http, statcan, treasury

FIXTURES = Path(__file__).parent / "fixtures"
EBP = (FIXTURES / "frb" / "ebp_excerpt.csv").read_bytes()
LINK = '<a href="/econres/notes/feds-notes/ebp_csv.csv">CSV</a>'


def recorded(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def serve(monkeypatch: pytest.MonkeyPatch, reply: Callable[[str], bytes]) -> None:
    monkeypatch.setattr(http, "fetch", lambda url, **kwargs: reply(url))


def test_boc(monkeypatch: pytest.MonkeyPatch) -> None:
    serve(
        monkeypatch,
        lambda u: recorded("boc/series.json" if "/series/" in u else "boc/observations.json"),
    )
    assert "Target for the overnight rate" in boc.describe("V39079").label
    series = boc.observations("V39079")
    assert series["2023-07-12"] == 4.75
    assert series["2023-07-13"] == 5.0
    with pytest.raises(DataError, match="no observations"):
        boc.parse(b'{"observations": []}', "V39079")


def test_statcan(monkeypatch: pytest.MonkeyPatch) -> None:
    def reply(url: str) -> bytes:
        if "SeriesInfo" in url:
            return recorded("statcan/info.json")
        return recorded("statcan/codes.json" if "Code" in url else "statcan/unemployment.json")

    serve(monkeypatch, reply)
    label = statcan.describe("v2062815")
    assert "Seasonally adjusted" in label.label
    assert (label.unit, label.frequency) == ("Percent", "Monthly")
    assert statcan.observations("v2062815").tolist() == [13.7, 14.2, 12.6]
    with pytest.raises(DataError, match="received vector"):
        statcan.observations("v1")
    with pytest.raises(DataError, match="request failed"):
        statcan.parse(b'[{"status": "FAILED", "object": null}]', "v1")


def test_treasury(monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, lambda u: recorded("treasury/curve.csv"))
    series = treasury.observations("10 Yr - 2 Yr")
    assert series["2026-12-28"] == pytest.approx(0.19)
    assert series.index.is_monotonic_increasing
    with pytest.raises(DataError, match="missing columns"):
        treasury.observations("11 Yr - 2 Yr")


def _eia_reply(rows: list[dict[str, Any]]) -> bytes:
    """Hand-written from EIA's API documentation: no key was available to record one."""
    return json.dumps({"response": {"data": rows}}).encode()


def test_eia_pages_and_keeps_negative_prices(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EIA_API_KEY", "test-key")
    monkeypatch.setattr(eia, "PAGE_SIZE", 2)
    common = {"series": "RWTC", "series-description": "WTI Spot", "units": "$/BBL"}
    days = [("2020-04-17", "18.31"), ("2020-04-20", "-36.98"), ("2020-04-21", "8.91")]
    rows = [{"period": d, "value": v, **common} for d, v in days]

    def fetch(url: str, *, params: dict[str, str], secret_params: dict[str, str]) -> bytes:
        assert secret_params == {"api_key": "test-key"}
        assert "api_key" not in params
        start = int(params["offset"])
        return _eia_reply(rows[start : start + int(params["length"])])

    monkeypatch.setattr(http, "fetch", fetch)
    assert eia.observations("RWTC").tolist() == [18.31, -36.98, 8.91]
    assert eia.describe("RWTC").unit == "$/BBL"
    with pytest.raises(DataError, match="wrong series"):
        eia.observations("RBRTE")


def test_frb_link_is_discovered_and_checked() -> None:
    expected = "https://www.federalreserve.gov/econres/notes/feds-notes/ebp_csv.csv"
    assert frb.find_csv_url(LINK + LINK) == expected
    for page in (
        "<p>no link</p>",
        LINK + '<a href="/other/ebp_old.csv">old</a>',
        '<a href="https://example.com/ebp_csv.csv">CSV</a>',
    ):
        with pytest.raises(DataError):
            frb.find_csv_url(page)


def test_frb_download_follows_the_link(monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, lambda u: EBP if u.endswith(".csv") else LINK.encode())
    assert frb.download("ebp") == EBP
    assert "Excess bond premium" in frb.describe("ebp").label


def test_frb_parse(caplog: pytest.LogCaptureFixture) -> None:
    assert frb.parse(EBP, "gz_spread")["1973-01-01"] == pytest.approx(1.1307714)
    assert frb.parse(EBP, "ebp")["1973-01-01"] == pytest.approx(-0.0464567)
    with caplog.at_level(logging.WARNING):
        assert len(frb.parse(EBP + b",,,\n", "ebp")) == 30
    assert "blank row" in caplog.text
    lines = EBP.splitlines(keepends=True)
    with pytest.raises(DataError, match="consecutive"):
        frb.parse(b"".join(lines[:5] + lines[6:]), "ebp")
    with pytest.raises(DataError, match="missing values"):
        frb.parse(EBP + b"1975-07-01,,,\n", "ebp")
    with pytest.raises(DataError, match="missing columns"):
        frb.parse(b"date,ebp\n1973-01-01,1\n", "ebp")
