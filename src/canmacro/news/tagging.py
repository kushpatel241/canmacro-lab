"""Deterministic keyword mapping from headlines to macro drivers and sectors (section 12).

No ML. Every tag records the keyword that matched, so a reader can check the mapping by eye.
"""

from dataclasses import dataclass

from canmacro.config import NewsConfig
from canmacro.news.feeds import Headline


@dataclass(frozen=True)
class Tag:
    driver: str
    keyword: str
    sectors: tuple[str, ...]


def tag(headline: Headline, news: NewsConfig) -> list[Tag]:
    """Case-insensitive substring match against each driver's keyword list.

    At most one tag per driver, holding the first keyword that matched.
    """
    lowered = headline.title.lower()
    out = []
    for driver_name, driver in news.drivers.items():
        for keyword in driver.keywords:
            if keyword.lower() in lowered:
                out.append(Tag(driver_name, keyword, tuple(driver.sectors)))
                break
    return out


def tag_all(headlines: list[Headline], news: NewsConfig) -> dict[str, list[Tag]]:
    """Map each headline's URL to its tags."""
    return {h.url: tag(h, news) for h in headlines}
