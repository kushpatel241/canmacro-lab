"""Live portfolio page. Reads committed files and never writes to live/."""

import streamlit as st

from canmacro.app.components import live_view, page
from canmacro.data import DataError
from canmacro.live import expected, ledger, signals

page.begin("Live portfolio")
st.info(live_view.EXPERIMENT)
config = page.settings()
found, rows = signals.read(), ledger.read()
if not found:
    st.info(live_view.NOT_STARTED)
else:
    st.markdown(f"**The rule:** {live_view.rule(found[0], config)}")
    st.markdown(live_view.latest(found[-1], config))
    if rows.empty:
        st.info(live_view.WAITING)
    else:
        so_far = live_view.record(rows, found, config)
        first, second, third, fourth = st.columns(4)
        first.metric("Days of live history", so_far.days)
        second.metric("Live portfolio", f"{so_far.portfolio:+.2f}%")
        third.metric("XIC buy and hold", f"{so_far.benchmark:+.2f}%")
        least = config.live.min_tracking_days
        error = so_far.tracking_error
        fourth.metric(
            "Tracking error vs backtest",
            f"Needs {least} days" if error is None else f"{error:.2f}% a year",
            help="How far the live returns stray from the same rule rerun on later data. It comes "
            "from revised data and from days without a signal.",
        )
        try:
            planned = expected.load()
            st.plotly_chart(live_view.chart(rows, planned), key="live")
            st.markdown(live_view.position(rows, planned))
            st.caption(
                f"The range resamples the backtest from {planned.meta['backtest_from']} to "
                f"{planned.meta['backtest_to']} ({planned.meta['resamples']:,} resamples, seed "
                f"{planned.meta['seed']}) and was fixed before the first signal. It assumes the "
                "future behaves like that past."
            )
        except DataError as problem:
            st.error(str(problem))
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
