"""Live portfolio page. Reads committed files and never writes to live/."""

import streamlit as st

from canmacro.app.components import live_view, page
from canmacro.data import DataError
from canmacro.live import expected, ledger, signals

page.begin("Live portfolio")
st.info(live_view.EXPERIMENT)
config = page.settings()
st.markdown(f"**The rule.** {live_view.rule(signals.chosen(config), config)}")

st.header("The prediction")
st.markdown(live_view.PLAIN)
planned: expected.Expected | None = None
try:
    planned = expected.load()
except DataError as problem:
    st.error(str(problem))
if planned is not None:
    st.markdown(live_view.found(planned))
    st.info(live_view.prediction(planned, config))
    st.markdown(live_view.strength(planned, config))
    st.caption(
        f"Fixed on {planned.meta['fixed_on']}, before the first signal. The range resamples the "
        f"{planned.meta['panel']} panel's backtest, {planned.meta['backtest_from']} to "
        f"{planned.meta['backtest_to']} ({planned.meta['resamples']:,} resamples, seed "
        f"{planned.meta['seed']}, input hash {planned.meta['input_hash']}). It assumes that the "
        "future behaves like that past. The full result is in "
        "data/live_backtest.md, and the reasoning in PREREGISTRATION.md, section 10."
    )

st.header("The record so far")
found, rows = signals.read(), ledger.read()
if not found:
    st.info(live_view.NOT_STARTED)
else:
    st.markdown(live_view.latest(found[-1], config))
    if rows.empty:
        st.info(live_view.WAITING)
    else:
        so_far = live_view.record(rows, found, config)
        first, second, third, fourth, fifth = st.columns(5)
        first.metric("Days of live history", so_far.days)
        second.metric("Days away from XIC", so_far.active)
        third.metric("Live portfolio", f"{so_far.portfolio:+.2f}%")
        fourth.metric("XIC buy and hold", f"{so_far.benchmark:+.2f}%")
        least = config.live.min_tracking_days
        error = so_far.tracking_error
        fifth.metric(
            "Tracking error",
            f"In {least - so_far.days} days" if error is None else f"{error:.2f}%",
            help="A yearly figure. It shows "
            "how far the live returns stray from the same rule rerun on later data. It comes "
            "from revised data and from days without a signal.",
        )
        if planned is not None:
            st.plotly_chart(live_view.against_xic(rows, planned), key="relative")
            st.table(live_view.judged(rows, planned, config), hide_index=True)
            st.plotly_chart(live_view.chart(rows, planned), key="live")
            st.markdown(live_view.position(rows, planned))
        if so_far.missed:
            many = "days have" if so_far.missed > 1 else "day has"
            st.warning(
                f"{so_far.missed} trading {many} no signal file, because the daily job did not "
                "finish. The last signal stayed in force. No file is ever added later."
            )
        st.subheader("Last days in the ledger")
        st.table(live_view.table(rows), hide_index=True)
st.subheader("How you can check this record")
st.markdown(live_view.PROOF)
page.end()
