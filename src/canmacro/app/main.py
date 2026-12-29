"""Streamlit entry point."""

import streamlit as st

from canmacro.app.components import page

page.begin("Canadian Macro Regime & Sector Response Lab")
st.markdown(
    "Which Canadian equity sectors have historically performed well under which macroeconomic "
    "conditions, and does that relationship survive honest testing?\n\n"
    "- **Regimes** shows how each month was classified, and how little data each regime has.\n"
    "- **Sector response** shows what each sector did next, with 95% confidence intervals, on two "
    "sample windows side by side.\n"
    "- **Strategy lab** lets you build a sector strategy and test it honestly. It can say that a "
    "strategy fails or is not validated, never that it works.\n"
    "- **Live portfolio** follows one fixed rule on paper, with every signal committed on its "
    "day.\n"
    "- **News** tags today's Bank of Canada and Statistics Canada headlines against the same "
    "macro drivers, and shows a once-a-day LLM summary. It is contextual only and feeds no "
    "signal."
)
page.end()
