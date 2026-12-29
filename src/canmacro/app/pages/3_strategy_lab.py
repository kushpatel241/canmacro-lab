"""Strategy Lab page. Only the reference portfolios exist so far."""

import streamlit as st

from canmacro.app.components import display, page

page.begin("Strategy Lab")
st.write(
    "Strategies cannot be built here yet, and none has been tested: the trial count is 0. "
    "These are the two portfolios every strategy will be compared with."
)
found = page.saved_results()
costs = found.meta["costs"]
assert isinstance(costs, dict)
st.table(display.references(found.references), hide_index=True)
st.caption(
    f"Net figures charge {costs['transaction_bps']:.0f} basis points per unit of one-way turnover. "
    f"Neither portfolio holds shorts. {display.short_note(costs)} "
    "Equal-weight sectors rebalance on the first trading day of each month."
)
st.caption(display.METRIC_NOTE)
st.subheader("Does execution timing matter?")
st.markdown(display.TIMING_NOTE)
st.table(display.timing_gap(found.references, ["portfolio", "panel"]), hide_index=True)
st.subheader("Calendar-year returns before costs")
st.dataframe(found.calendar_years.set_index("year").style.format("{:.1f}%"))
page.end()
