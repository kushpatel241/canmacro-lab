"""Regime timeline, month counts and statistical power."""

import streamlit as st

from canmacro.app.components import charts, display, page

page.begin("Regimes")
found, config = page.saved_results(), page.settings()
labels = {r.id: r.label for r in config.regimes.regimes}
names, warn = display.sector_names(config), config.regimes.min_observations_warning
current = found.meta["current"]
assert isinstance(current, dict)

st.metric(f"Latest reading, {current['month']}", labels[current["regime"]])
st.write("The yield curve is " + ("inverted." if current["curve_inverted"] else "not inverted."))

panels = config.sectors.panels
st.plotly_chart(
    charts.regime_timeline(
        found.months,
        config.regimes.regimes,
        config.cycles.recessions,
        {"Secondary panel starts": panels.secondary.start.isoformat()},
    ),
    theme=None,
)
st.caption("Grey bands are Canadian recessions dated by the C.D. Howe Institute.")

st.subheader("How much each regime can tell us")
st.markdown(
    "**Detectable** is the smallest true gap from XIC, in percent per month, that this many months "
    "would detect 80% of the time at 95% confidence. A real effect smaller than this would "
    "usually be missed."
)
st.table(
    display.month_counts(found.counts, found.regime_response, labels, names, warn), hide_index=True
)
thin = found.counts[found.counts["months"] < warn]
if len(thin):
    st.warning(f"⚠ Some regimes have fewer than {warn} months. Conclusions there are weak.")
rates = found.meta["transitions_per_year"]
assert isinstance(rates, dict)
st.write(
    f"The regime changes {rates['primary']} times a year in the primary panel and "
    f"{rates['secondary']} in the secondary, with no smoothing applied."
)
page.end()
