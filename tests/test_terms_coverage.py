import datetime as dt

import pandas as pd
import pytest
import requests

from canmacro.config import Config, load_config
from canmacro.data import DataError, coverage, http, terms

CONFIG = load_config()


def test_reviewed_providers_are_allowed() -> None:
    for name in ("boc", "statcan", "treasury", "eia", "frb", "yahoo"):
        terms.require(name)


@pytest.mark.parametrize(
    "url", ["https://www.blackrock.com/ca", "https://www.rbcgam.com/en/ca", "https://example.com"]
)
def test_other_sites_are_never_contacted(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def request(*args: object, **kwargs: object) -> None:
        pytest.fail("a request was sent")

    monkeypatch.setattr(requests, "request", request)
    with pytest.raises(DataError, match=r"does not allow automated|Review its terms first"):
        http.fetch(url)


def test_unreviewed_terms_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    entry = CONFIG.providers.providers["boc"].model_copy(update={"terms_reviewed": None})
    monkeypatch.setattr(terms, "_providers", lambda: {"boc": entry})
    with pytest.raises(DataError, match="have not been reviewed"):
        terms.require_host("www.bankofcanada.ca")


def test_yahoo_depends_on_the_owner_exception(monkeypatch: pytest.MonkeyPatch) -> None:
    entry = CONFIG.providers.providers["yahoo"].model_copy(update={"owner_exception": None})
    monkeypatch.setattr(terms, "_providers", lambda: {"yahoo": entry})
    with pytest.raises(DataError, match="does not allow automated"):
        terms.require("yahoo")


def test_config_needs_a_terms_entry_for_every_source() -> None:
    raw = CONFIG.model_dump()
    del raw["providers"]["providers"]["eia"]
    with pytest.raises(ValueError, match="no terms entry"):
        Config.model_validate(raw)


def test_window_counts_only_whole_cycles() -> None:
    recessions = CONFIG.cycles.recessions
    assert [r.peak for r in recessions] == [dt.date(2008, 10, 1), dt.date(2020, 2, 1)]

    def spans(start: str) -> dict[str, tuple[pd.Timestamp, pd.Timestamp]]:
        end = pd.Timestamp("2026-12-24")
        early = pd.Timestamp("2001-02-22")
        return {"macro": (early, end), "fund": (pd.Timestamp(start), end)}

    short = coverage.window(spans("2012-01-24"), recessions)
    assert (short.limited_by, short.recessions, short.full_cycles) == ("fund", 1, 0)
    assert short.years == pytest.approx(14.9, abs=0.05)
    long = coverage.window(spans("2005-12-28"), recessions)
    assert (long.recessions, long.full_cycles) == (2, 1)
    # Starting inside a recession leaves its trough but not its peak.
    middle = coverage.window(spans("2009-01-02"), recessions)
    assert (middle.recessions, middle.full_cycles) == (1, 1)
