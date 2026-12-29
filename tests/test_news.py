"""News ingestion, tagging and LLM guardrails (section 12). No test touches the network
(conftest blocks sockets) or a real LLM: every provider here is a stub.
"""

import datetime as dt
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from synthetic import CONFIG

from canmacro.config import NewsFeed
from canmacro.data import DataError, http, terms
from canmacro.news.feeds import Headline, dedupe, fetch_all, fetch_one
from canmacro.news.summarize import (
    AnthropicProvider,
    DayContext,
    Provider,
    template_summary,
    violates_guardrails,
)
from canmacro.news.summarize import summarize as run_summarize
from canmacro.news.tagging import tag, tag_all

NOW = dt.datetime(2026, 12, 29, tzinfo=dt.UTC)
FIXTURES = Path(__file__).parent / "fixtures"


def headline(title: str, url: str = "https://example.org/a", source: str = "Test") -> Headline:
    return Headline(source=source, title=title, url=url, published=NOW)


class StubProvider(Provider):
    """Returns a fixed script of responses, one call per entry."""

    def __init__(self, script: list[str]) -> None:
        self.script = list(script)
        self.calls = 0

    def complete(self, system: str, user: str, max_tokens: int) -> str:
        self.calls += 1
        return self.script.pop(0)


def test_every_feed_host_is_reviewed_and_permitted() -> None:
    for feed in CONFIG.news.feeds:
        terms.require(feed.provider)  # raises DataError if not reviewed or prohibited


def test_tagging_matches_keyword_and_sector_and_is_auditable() -> None:
    tags = tag(headline("Bank of Canada raises the policy rate by 25 basis points"), CONFIG.news)
    assert any(t.driver == "rates" and "financials" in t.sectors for t in tags)
    assert any(t.keyword.lower() in "bank of canada raises the policy rate" for t in tags)


def test_tagging_is_deterministic_and_case_insensitive() -> None:
    a = tag(headline("WTI crude surges on OPEC cut"), CONFIG.news)
    b = tag(headline("wti CRUDE surges on opec cut"), CONFIG.news)
    assert [t.driver for t in a] == [t.driver for t in b] == ["oil"]


def test_tagging_finds_no_driver_in_an_unrelated_headline() -> None:
    assert tag(headline("Local bakery wins a pastry award"), CONFIG.news) == []


def test_tag_all_keys_by_url() -> None:
    h1, h2 = headline("Oil prices rise", "https://x/1"), headline("A bakery story", "https://x/2")
    tags = tag_all([h1, h2], CONFIG.news)
    assert tags["https://x/1"] and tags["https://x/2"] == []


def test_dedupe_drops_repeated_urls() -> None:
    h = [headline("Same story", "https://x/1"), headline("Same story, again", "https://x/1")]
    assert len(dedupe(h)) == 1


def test_dedupe_drops_near_identical_titles_at_different_urls() -> None:
    h = [
        headline("Bank of Canada raises rate!", "https://x/1"),
        headline("bank of canada raises rate", "https://x/2"),
    ]
    assert len(dedupe(h)) == 1


def test_dedupe_keeps_distinct_headlines() -> None:
    h = [headline("Oil prices rise", "https://x/1"), headline("CPI falls", "https://x/2")]
    assert len(dedupe(h)) == 2


def test_guardrail_blocklist_catches_a_forecast_style_phrase() -> None:
    blocklist = CONFIG.news.llm.blocklist
    assert violates_guardrails("Energy stocks will rise next quarter.", blocklist) is not None
    assert violates_guardrails("Investors should buy financials now.", blocklist) is not None
    assert violates_guardrails("Today's headlines relate to: oil, rates.", blocklist) is None


def test_summarize_accepts_a_clean_first_response() -> None:
    context = DayContext("2026-12-29", "Growth+/Inflation+", [], [], {})
    text = "Today's headlines relate to oil and rates."
    provider = StubProvider([text])
    assert run_summarize(context, CONFIG.news, provider) == text
    assert provider.calls == 1


def test_summarize_rejects_a_forecast_then_falls_back_to_template() -> None:
    """Proof the guardrail blocklist rejects a forecast-style output (Phase 8 report, section 14):
    two forecasting attempts are both rejected, and the daily job falls back to a template with
    no third model call.
    """
    h = headline("Bank of Canada raises the policy rate")
    tags = tag_all([h], CONFIG.news)
    context = DayContext("2026-12-29", "Growth+/Inflation+", ["boc_hike"], [h], tags)
    provider = StubProvider(
        [
            "Energy and financial stocks will likely rise after this announcement.",
            "Investors should buy into rate-sensitive sectors now.",
        ]
    )
    result = run_summarize(context, CONFIG.news, provider)
    assert provider.calls == 2  # rejected once, retried once, then the template -- no 3rd call
    assert result == template_summary(context)
    assert "rates" in result


def test_template_summary_names_no_driver_when_none_matched() -> None:
    context = DayContext("2026-12-29", "Growth+/Inflation+", [], [], {})
    assert "No headline" in template_summary(context)


def test_unreviewed_host_is_refused() -> None:
    with pytest.raises(DataError):
        terms.require("not_a_real_provider")


def test_fetch_one_parses_and_drops_an_entry_with_no_link(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = (FIXTURES / "news" / "boc_sample.rss").read_bytes()
    monkeypatch.setattr(http, "fetch", lambda url, **kwargs: raw)
    feed = NewsFeed(id="x", name="Bank of Canada press releases", provider="boc", url="https://x")
    found = fetch_one(feed, limit=40)
    assert [h.title for h in found] == [
        "Bank of Canada raises the policy rate by 25 basis points",
        "Bank of Canada announces finalists for the Governor's Challenge",
    ]
    assert found[0].url == "https://www.bankofcanada.ca/2026/12/sample-release-one/"
    assert found[0].published == dt.datetime(2026, 12, 9, 9, 47, 11, tzinfo=dt.UTC)


def test_fetch_one_respects_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = (FIXTURES / "news" / "boc_sample.rss").read_bytes()
    monkeypatch.setattr(http, "fetch", lambda url, **kwargs: raw)
    feed = NewsFeed(id="x", name="Bank of Canada press releases", provider="boc", url="https://x")
    assert len(fetch_one(feed, limit=1)) == 1


def test_fetch_all_dedupes_across_feeds(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = (FIXTURES / "news" / "boc_sample.rss").read_bytes()
    monkeypatch.setattr(http, "fetch", lambda url, **kwargs: raw)
    feeds = [
        NewsFeed(id="a", name="Bank of Canada press releases", provider="boc", url="https://x/a"),
        NewsFeed(id="b", name="Bank of Canada press releases", provider="boc", url="https://x/b"),
    ]
    assert len(fetch_all(feeds, limit_per_feed=40)) == 2  # same two headlines from both feeds


def test_anthropic_provider_sends_the_system_prompt_and_returns_the_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    class FakeMessages:
        def create(self, **kwargs: object) -> SimpleNamespace:
            captured.update(kwargs)
            return SimpleNamespace(content=[SimpleNamespace(type="text", text="ok")])

    class FakeClient:
        def __init__(self, api_key: str) -> None:
            captured["api_key"] = api_key
            self.messages = FakeMessages()

    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    provider = AnthropicProvider("claude-haiku-5-5")
    assert provider.complete("system text", "user text", 100) == "ok"
    assert captured["model"] == "claude-haiku-5-5"
    assert captured["system"] == "system text"
    assert captured["api_key"] == "test-key"


def test_anthropic_provider_fails_clearly_with_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(Exception, match="ANTHROPIC_API_KEY"):
        AnthropicProvider("claude-haiku-5-5").complete("s", "u", 100)


def test_anthropic_provider_retries_a_server_error_then_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = {"n": 0}

    class FakeMessages:
        def create(self, **kwargs: object) -> SimpleNamespace:
            attempts["n"] += 1
            if attempts["n"] == 1:
                reply = httpx2.Response(503, request=httpx2.Request("POST", "https://x"))
                raise anthropic.APIStatusError("server error", response=reply, body=None)
            return SimpleNamespace(content=[SimpleNamespace(type="text", text="ok")])

    class FakeClient:
        def __init__(self, api_key: str) -> None:
            self.messages = FakeMessages()

    monkeypatch.setattr(anthropic, "Anthropic", FakeClient)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    assert AnthropicProvider("claude-haiku-5-5").complete("s", "u", 100) == "ok"
    assert attempts["n"] == 2
