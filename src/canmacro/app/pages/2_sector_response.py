"""Sector returns after each regime and event, on both panels."""

import streamlit as st

from canmacro.app.components import display, page

page.begin("Sector response")
found, config = page.saved_results(), page.settings()
names = display.sector_names(config)
st.markdown(
    "**Excess return** is the sector's return minus XIC's, measured from the close of the day the "
    "condition was known. Brackets hold the 95% confidence interval. **Stable across panels** is "
    "*no* when the sign differs, or when either panel's estimate is outside the other's interval."
)

kind = st.radio("Condition", ["Regimes", "Events"], horizontal=True)
if kind == "Regimes":
    labels = {r.id: r.label for r in config.regimes.regimes}
    shown, everything = found.regime_response, found.regime_response
else:
    events = {e.id: e for e in config.events.events}
    labels = {k: e.name for k, e in events.items()}
    everything = found.event_response
    choice = st.selectbox("Event", list(events), format_func=lambda k: labels[k])
    horizon = st.select_slider("Months ahead", config.events.horizons_months)
    shown = everything[(everything["id"] == choice) & (everything["horizon_months"] == horizon)]
    st.markdown(f"**Why it might matter:** {events[choice].mechanism}")
    if note := events[choice].ui_note:
        st.warning(note)

st.caption(display.chance_note(everything, kind.lower().removesuffix("s")))
if shown.empty:
    st.write("No episode in either panel has finished this window.")
else:
    # A plain table wraps its text, so the verdicts and stability are never scrolled off screen.
    st.table(display.headline(shown, names, labels).set_index(["Condition", "Sector"]))
    st.caption(
        "⚠ marks fewer than 24 observations. n counts observations; where return windows overlap, "
        "the number that do not is shown too, and intervals are widened to match it."
    )
    st.subheader("Spread of outcomes")
    st.dataframe(display.dispersion(shown, names, labels), hide_index=True)
    st.caption("Minimum and maximum have no interval, because resampling cannot estimate extremes.")

st.subheader("Mechanisms")
for sector in config.sectors.sectors.values():
    if sector.ticker in set(shown["sector"]):
        with st.expander(names[sector.ticker]):
            for m in sector.mechanisms:
                st.markdown(f"- **{m.driver}** ({m.direction}): {m.mechanism}")
page.end()
