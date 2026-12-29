"""Streamlit entry point."""

import streamlit as st

from canmacro.app.components import page

page.begin("Canadian Macro Regime & Sector Response Lab")
st.markdown(
    "Which Canadian equity sectors have historically performed well under which macroeconomic "
    "conditions, and does that relationship survive honest testing?\n\n"
    "- **Regimes** shows how each month was classified, and how little data each regime has.\n"
    "- **Sector response** shows what each sector did next, with 95% confidence intervals, on two "
    "sample windows side by side.\n\n"
    "The strategy, live portfolio and news pages are not built yet."
)
page.end()
