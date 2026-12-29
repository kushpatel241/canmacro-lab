"""RSS ingestion: fetch, parse, deduplicate. Stores headline, source, timestamp and URL
only -- never article bodies. `http.fetch` refuses any host not reviewed in providers.yaml.
"""

import datetime as dt
import logging
import re
from dataclasses import dataclass

import feedparser

from canmacro.config import NewsFeed
from canmacro.data import http

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Headline:
    source: str
    title: str
    url: str
    published: dt.datetime


def _normalize(title: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace -- for near-duplicate matching."""
    return re.sub(r"[^a-z0-9 ]", "", re.sub(r"\s+", " ", title.lower())).strip()


def _entry_time(entry: object) -> dt.datetime:
    get = entry.get  # type: ignore[attr-defined]
    parsed_time = get("published_parsed") or get("updated_parsed")
    if parsed_time is None:
        return dt.datetime.now(dt.UTC)
    year, month, day, hour, minute, second = parsed_time[:6]
    return dt.datetime(year, month, day, hour, minute, second, tzinfo=dt.UTC)


def fetch_one(feed: NewsFeed, limit: int) -> list[Headline]:
    """Fetch and parse one feed, keeping at most `limit` entries."""
    raw = http.fetch(feed.url)
    parsed = feedparser.parse(raw)
    out = []
    for entry in parsed.entries[:limit]:
        title, link = entry.get("title"), entry.get("link")
        if not title or not link:
            continue
        published = _entry_time(entry)
        out.append(Headline(source=feed.name, title=title.strip(), url=link, published=published))
    log.info("%s: fetched %s headline(s)", feed.name, len(out))
    return out


def dedupe(headlines: list[Headline]) -> list[Headline]:
    """Drop repeats by URL, then by normalized title, keeping the first occurrence."""
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    out = []
    for h in headlines:
        norm = _normalize(h.title)
        if h.url in seen_urls or norm in seen_titles:
            continue
        seen_urls.add(h.url)
        seen_titles.add(norm)
        out.append(h)
    return out


def fetch_all(feeds: list[NewsFeed], limit_per_feed: int) -> list[Headline]:
    headlines = [h for feed in feeds for h in fetch_one(feed, limit_per_feed)]
    return dedupe(headlines)
