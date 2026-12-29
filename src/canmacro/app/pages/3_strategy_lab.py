"""Strategy Lab page. One preregistered strategy and the reference portfolios so far."""

import streamlit as st

from canmacro.app.components import display, page, session

page.begin("Strategy Lab")
found = page.saved_results()
tested, config = page.strategy_results(), page.settings()
costs, meta, tests = found.meta["costs"], tested.meta, tested.strategy_tests
assert isinstance(costs, dict)

st.write(
    "You cannot build strategies here yet. One simple rule has been put through every test, to "
    "show how a result is judged."
)
st.warning(display.SESSION_WARNING)
registered, own = st.columns(2)
registered.metric("Registered trials (N, governs)", str(meta["trials"]))
own.metric("Trials this session (not persisted)", str(session.count()))
st.header("Test case: XIC above its moving average")
st.write(display.TREND_RULE)
for _, row in tests[tests["timing"] == "next_close"].iterrows():
    text = display.verdict_box(row, config.validation, config.costs.transaction_cost_bps)
    failed = "Fails:" in text
    (st.error if failed else st.success)(
        f"**{row['panel'].capitalize()} panel, {row['opened']} to {row['last']}**\n\n{text}"
    )
st.caption(
    f"{display.TRIAL_NOTE} Strategy data as of {meta['data_as_of']}, seed {meta['seed']}, "
    f"{meta['resamples']:,} resamples, input hash {meta['input_hash']}."
)

st.subheader("In-sample against out-of-sample")
st.table(display.degradation(tests), hide_index=True)
st.caption(display.WALK_NOTE)
st.table(display.periods(tested.strategy_periods), hide_index=True)
for name in ("primary", "secondary"):
    st.markdown(display.periods_note(tested.strategy_periods, name))
st.markdown(f"{display.TIMING_NOTE} {display.PRICE_SIGNAL_NOTE}")
st.subheader("Is it better than holding XIC?")
st.table(display.sharpe_evidence(tests), hide_index=True)
st.caption("Out-of-sample and after costs, with 95% bootstrap intervals.")
st.subheader("Overfitting and luck")
st.table(display.overfitting(tests), hide_index=True)
st.table(display.deflated(tests, session.count()), hide_index=True)
st.markdown(display.CASH_NOTE)
panel = st.radio("Panel", ["primary", "secondary"], format_func=str.capitalize, horizontal=True)
st.subheader("All metrics")
st.table(display.sample_metrics(tested.strategy_metrics, panel), hide_index=True)
st.subheader("Every yearly choice")
st.table(display.folds(tested.strategy_folds, panel), hide_index=True)
with st.expander("Every variant, after costs"):
    st.table(display.variants(tested.strategy_variants), hide_index=True)

st.header("Reference portfolios")
st.write("Every strategy is compared with these two.")
st.table(display.references(found.references), hide_index=True)
st.caption(
    f"Net figures charge {costs['transaction_bps']:.0f} basis points per unit of one-way turnover. "
    f"Nothing on this page holds shorts. {display.short_note(costs)} "
    "Equal-weight sectors rebalance once a month."
)
st.caption(display.METRIC_NOTE)
st.subheader("Does execution timing matter?")
st.markdown(display.TIMING_NOTE)
st.table(display.timing_gap(found.references, ["portfolio", "panel"]), hide_index=True)
st.subheader("Calendar-year returns before costs")
st.dataframe(found.calendar_years.set_index("year").style.format("{:.1f}%"))
page.end()
