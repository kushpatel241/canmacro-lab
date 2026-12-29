"""LLM context summaries with guardrails (section 12).

The model may only (1) say which macro drivers today's headlines relate to and (2) restate
the already-computed historical sector relationships. It must never forecast, predict,
recommend, or use directional language about the future. Guardrails are enforced twice: in
the system prompt, and by a post-process blocklist check that rejects and retries once,
then falls back to a template summary with no model call.

One summary per day, generated only by the daily job -- `summarize()` must never be called
from the Streamlit app, which makes no outbound calls at all (A1).
"""

import logging
from dataclasses import dataclass

from canmacro.config import NewsConfig, require_secret
from canmacro.data import http
from canmacro.news.feeds import Headline
from canmacro.news.tagging import Tag

log = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You summarize Canadian macro news headlines for a research page about historical, "
    "already-computed sector/macro relationships. You may ONLY: (1) say which macro drivers "
    "(rates, inflation, oil, CAD, housing, credit, China demand) today's headlines relate to, "
    "and (2) restate the historical sector relationships already given to you below. "
    "You must NEVER forecast, predict, recommend, or use directional language about the "
    "future (for example: will rise, will fall, should buy, should sell, expect, outlook, "
    "likely to, going to). Give no investment advice of any kind. Write at most three plain "
    "sentences, with no markdown."
)


@dataclass(frozen=True)
class DayContext:
    date: str
    regime: str
    fired_events: list[str]
    headlines: list[Headline]
    tags: dict[str, list[Tag]]  # headline URL -> matched tags


def _user_prompt(context: DayContext) -> str:
    lines = [f"Date: {context.date}", f"Regime: {context.regime}"]
    if context.fired_events:
        lines.append(f"Events today: {', '.join(context.fired_events)}")
    lines.append("Headlines:")
    for h in context.headlines:
        drivers = ", ".join(t.driver for t in context.tags.get(h.url, []))
        lines.append(f"- [{h.source}] {h.title} (matched drivers: {drivers or 'none'})")
    return "\n".join(lines)


def violates_guardrails(text: str, blocklist: list[str]) -> str | None:
    """Return the matched blocklist phrase, or None if the text is clean."""
    lowered = text.lower()
    for phrase in blocklist:
        if phrase.lower() in lowered:
            return phrase
    return None


def template_summary(context: DayContext) -> str:
    """A guaranteed-safe fallback: no model call, just names the drivers that matched."""
    drivers = sorted({t.driver for tags in context.tags.values() for t in tags})
    if not drivers:
        return "No headline today matched a tracked macro driver."
    return f"Today's headlines relate to: {', '.join(drivers)}. See the matched headlines below."


class Provider:
    def complete(self, system: str, user: str, max_tokens: int) -> str:
        raise NotImplementedError


class AnthropicProvider(Provider):
    """claude-api skill, Python SDK: client.messages.create, output_config.effort."""

    def __init__(self, model: str) -> None:
        self.model = model

    def complete(self, system: str, user: str, max_tokens: int) -> str:
        import anthropic

        client = anthropic.Anthropic(api_key=require_secret("ANTHROPIC_API_KEY"))

        def attempt() -> str:
            try:
                response = client.messages.create(
                    model=self.model,
                    max_tokens=max_tokens,
                    system=system,
                    output_config={"effort": "low"},
                    messages=[{"role": "user", "content": user}],
                )
            except (anthropic.RateLimitError, anthropic.APIConnectionError) as error:
                raise http.Transient(type(error).__name__) from None
            except anthropic.APIStatusError as error:
                if error.status_code >= 500:
                    raise http.Transient(f"HTTP {error.status_code}") from None
                raise
            return next((b.text for b in response.content if b.type == "text"), "")

        return http.retry(attempt, f"{self.model} summary")


class OpenAIProvider(Provider):
    """A second, configurable provider. Only exercised if `news.llm.provider` is "openai"."""

    def __init__(self, model: str) -> None:
        self.model = model

    def complete(self, system: str, user: str, max_tokens: int) -> str:
        import openai

        client = openai.OpenAI(api_key=require_secret("OPENAI_API_KEY"))

        def attempt() -> str:
            try:
                response = client.chat.completions.create(
                    model=self.model,
                    max_tokens=max_tokens,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                )
            except openai.RateLimitError as error:
                raise http.Transient(type(error).__name__) from None
            except openai.APIStatusError as error:
                if error.status_code >= 500:
                    raise http.Transient(f"HTTP {error.status_code}") from None
                raise
            return response.choices[0].message.content or ""

        return http.retry(attempt, f"{self.model} summary")


def make_provider(news: NewsConfig) -> Provider:
    if news.llm.provider == "anthropic":
        return AnthropicProvider(news.llm.model)
    return OpenAIProvider(news.llm.model)


def summarize(context: DayContext, news: NewsConfig, provider: Provider | None = None) -> str:
    """Generate today's summary. Rejects and retries once on a blocklist hit, then falls back
    to a template with no further model call. The caller is responsible for caching the
    result -- this function always makes at least one model call.
    """
    provider = provider or make_provider(news)
    user = _user_prompt(context)
    for attempt_number in (1, 2):
        text = provider.complete(SYSTEM_PROMPT, user, news.llm.max_output_tokens)
        hit = violates_guardrails(text, news.llm.blocklist)
        if hit is None:
            log.info("news summary attempt=%s accepted chars=%s", attempt_number, len(text))
            return text
        log.warning(
            "news summary attempt=%s rejected: matched blocklist phrase %r", attempt_number, hit
        )
    log.warning("news summary: both attempts rejected, using the template fallback")
    return template_summary(context)
