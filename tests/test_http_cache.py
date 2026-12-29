import logging
import time
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import requests

from canmacro.data import DataError, cache, http, terms


def _response(status: int, body: bytes = b"ok") -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = body
    return response


@pytest.fixture(autouse=True)
def _fast_and_fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    monkeypatch.setattr(terms, "require_host", lambda host: None)
    http._requests_made.clear()


def replay(monkeypatch: pytest.MonkeyPatch, outcomes: list[Any]) -> list[str]:
    methods: list[str] = []

    def request(method: str, url: str, **kwargs: Any) -> requests.Response:
        methods.append(method)
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        assert isinstance(outcome, requests.Response)
        return outcome

    monkeypatch.setattr(requests, "request", request)
    return methods


def test_retries_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    replay(monkeypatch, [requests.ConnectionError("x"), _response(503), _response(200)])
    assert http.fetch("https://example.com") == b"ok"


def test_gives_up_after_five_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    methods = replay(monkeypatch, [_response(500)] * 9)
    with pytest.raises(DataError, match="after 5 attempts"):
        http.fetch("https://example.com")
    assert len(methods) == 5


def test_client_errors_are_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    methods = replay(monkeypatch, [_response(404)] * 2)
    with pytest.raises(DataError, match="HTTP 404"):
        http.fetch("https://example.com", json=[1])
    assert methods == ["POST"]


def test_keys_never_reach_logs_or_errors(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    leaky = requests.ConnectionError("GET /?api_key=SECRET failed")
    replay(monkeypatch, [leaky] * 4 + [_response(403)])
    with caplog.at_level(logging.DEBUG), pytest.raises(DataError) as error:
        http.fetch("https://example.com", secret_params={"api_key": "SECRET"})
    assert "SECRET" not in caplog.text + str(error.value)


def test_request_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(http, "MAX_REQUESTS_PER_HOST", 1)
    replay(monkeypatch, [_response(200)] * 2)
    http.fetch("https://example.com/a")
    with pytest.raises(DataError, match="budget"):
        http.fetch("https://example.com/b")


def test_cache_hit_miss_and_restatement(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    days = pd.date_range("2026-01-01", periods=3)
    first = pd.DataFrame({"value": [1.0, 2.0]}, index=days[:2])
    second = pd.DataFrame({"value": [1.0, 2.5, 3.0]}, index=days)
    calls: list[int] = []

    def get(frame: pd.DataFrame, ttl: int) -> pd.DataFrame:
        def fetch() -> pd.DataFrame:
            calls.append(1)
            return frame

        return cache.get_or_fetch("p", "k", fetch, ttl, tmp_path)

    get(first, 100)
    assert get(second, 100)["value"].tolist() == [1.0, 2.0]
    assert len(calls) == 1
    with caplog.at_level(logging.WARNING):
        assert len(get(second, 0)) == 3
    assert "restated 1 past value" in caplog.text


def test_failed_refresh_never_serves_stale_data(tmp_path: Path) -> None:
    frame = pd.DataFrame({"value": [1.0]}, index=pd.date_range("2026-01-01", periods=1))
    cache.get_or_fetch("p", "k", lambda: frame, 100, tmp_path)

    def broken() -> pd.DataFrame:
        raise DataError("down")

    with pytest.raises(DataError, match="down"):
        cache.get_or_fetch("p", "k", broken, 0, tmp_path)
