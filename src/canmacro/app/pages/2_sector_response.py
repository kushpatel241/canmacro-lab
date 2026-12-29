"""Sector returns after each regime and event, on both panels."""

import streamlit as st

from canmacro.app.components import display, page
from canmacro.features import study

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

what = kind.lower().removesuffix("s")
if shown[shown["panel"] == "primary"]["detectable"].notna().any():
    st.info(display.null_statement(shown, what))
st.caption(display.chance_note(everything, what))
if shown.empty:
    st.write("No episode in either panel has finished this window.")
else:
    # A plain table wraps its text, so the verdicts and stability are never scrolled off screen.
    st.table(display.headline(shown, names, labels).set_index(["Condition", "Sector"]))
    st.caption(
        "⚠ marks fewer than 24 effective observations. **Raw n** counts every episode whose "
        "window has finished. **Effective n** counts only those whose return windows do not "
        "overlap, which is the real amount of evidence; the intervals are based on it. A "
        "**detectable gap** is the smallest true gap that would be found 80% of the time."
    )
    if kind == "Regimes":
        st.subheader("All sectors together")
        st.markdown(display.POOLED_NOTE)
        main = found.pooled_effects[found.pooled_effects["baseline"] == study.MAIN]
        st.table(display.pooled_effects(main, labels).set_index("Regime"))
        tests = found.joint_tests[found.joint_tests["baseline"] == study.MAIN]
        st.table(display.joint_tests(tests), hide_index=True)
        st.caption(
            "Sector fixed effects, with errors clustered by month and also by month and sector. "
            "The wider interval is shown, because three or four sectors are too few to rely on "
            "clustering by sector. The joint tests cluster by month. PREREGISTRATION.md fixed "
            "these rules before the results were computed."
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
