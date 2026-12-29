"""Fetch today's news, tag it, and write one cached summary for the day (section 12).

    python scripts/generate_news.py                     # GitHub Actions only
    python scripts/generate_news.py --preview out.json   # anywhere, without touching data/news/

Runs only in the daily job: the Streamlit app makes no outbound calls and reads the
committed file (A1). The LLM is called at most once per day, here, never on page load.
"""

import argparse
import datetime as dt
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

from canmacro.config import Config, load_config, load_local_env
from canmacro.live import signals
from canmacro.news import feeds, summarize, tagging

log = logging.getLogger("generate_news")
FOLDER = Path(__file__).resolve().parents[1] / "data" / "news"


def context_from_signals() -> tuple[str, list[str]]:
    """The latest saved signal's regime label and fired triggers, or "unknown" if none yet."""
    found = signals.read()
    if not found:
        return "unknown (no signal saved yet)", []
    latest = found[-1]
    regime = cast(dict[str, Any], latest["regime"])
    trigger_on = cast(dict[str, bool], latest["trigger_on"])
    fired = sorted(t for t, v in trigger_on.items() if v)
    return str(regime["label"]), fired


def build_day(config: Config, today: dt.date) -> summarize.DayContext:
    headlines = feeds.fetch_all(config.news.feeds, config.news.max_headlines_per_feed)
    headlines = headlines[: config.news.llm.max_input_headlines]
    tags = tagging.tag_all(headlines, config.news)
    regime, fired = context_from_signals()
    return summarize.DayContext(
        date=f"{today:%Y-%m-%d}",
        regime=regime,
        fired_events=fired,
        headlines=headlines,
        tags=tags,
    )


def record(context: summarize.DayContext, summary_text: str) -> dict[str, object]:
    return {
        "date": context.date,
        "regime": context.regime,
        "fired_events": context.fired_events,
        "headlines": [
            {
                "source": h.source,
                "title": h.title,
                "url": h.url,
                "published": h.published.isoformat(),
                "drivers": [t.driver for t in context.tags.get(h.url, [])],
                "matched_keyword": {t.driver: t.keyword for t in context.tags.get(h.url, [])},
            }
            for h in context.headlines
        ],
        "summary": summary_text,
        "generated_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
    }


def save(data: dict[str, object], folder: Path = FOLDER) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{data['date']}.json"
    text = json.dumps(data, indent=2) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    (folder / "latest.json").write_text(text, encoding="utf-8", newline="\n")
    return path


def main(arguments: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument(
        "--preview", type=Path, help="write today's record here and change nothing else"
    )
    options = parser.parse_args(arguments)
    load_local_env()
    config = load_config()
    today = dt.datetime.now(dt.UTC).date()
    existing = FOLDER / f"{today:%Y-%m-%d}.json"
    if not options.preview and existing.exists():
        print(f"{existing.name} already exists, so nothing was changed.")
        return 0
    context = build_day(config, today)
    summary_text = summarize.summarize(context, config.news)
    data = record(context, summary_text)
    if options.preview:
        options.preview.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {options.preview}. Nothing in data/news/ was changed.")
        return 0
    path = save(data)
    print(f"Saved {path.name} ({len(context.headlines)} headline(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
