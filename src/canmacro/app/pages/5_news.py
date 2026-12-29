"""News + LLM context layer (section 12). Reads the daily job's committed file only -- this
page never fetches a feed or calls an LLM itself.
"""

import json

import streamlit as st

from canmacro.app.components import page
from canmacro.config import ROOT

FOLDER = ROOT / "data" / "news"

BOUNDARY = (
    "**News here is contextual only. It does not feed any trading signal.** All backtests and "
    "the live record use macro and price data exclusively. A news-driven signal would need its "
    "own separate point-in-time backtest, which this project does not attempt."
)
GUARDRAIL_NOTE = (
    "The summary below is generated once a day, from only that day's headlines, the current "
    "regime, and the historical sector relationships already shown elsewhere on this site. It "
    "is instructed never to forecast, predict, recommend, or use directional language, and a "
    "blocklist check rejects and retries any output that does; a second rejection falls back to "
    "a plain template with no model call."
)

page.begin("News")
st.warning(BOUNDARY)

latest = FOLDER / "latest.json"
if not latest.exists():
    st.info("No news summary has been generated yet. The first one is written by the daily job.")
    page.end()
    st.stop()

data = json.loads(latest.read_text(encoding="utf-8"))

st.caption(f"{data['date']} · regime: {data['regime']} · generated {data['generated_at']}")
if data["fired_events"]:
    st.caption(f"Events that fired today: {', '.join(data['fired_events'])}")

st.subheader("Today's summary")
st.write(data["summary"])
st.caption(GUARDRAIL_NOTE)

st.subheader("Tagged headlines")
if not data["headlines"]:
    st.write("No headlines were retrieved today.")
for headline in data["headlines"]:
    drivers = ", ".join(headline["drivers"]) if headline["drivers"] else "no driver matched"
    st.markdown(f"**[{headline['title']}]({headline['url']})**  \n{headline['source']} · {drivers}")
    for driver, keyword in headline["matched_keyword"].items():
        st.caption(f'matched "{keyword}" -> {driver}')

page.end()
