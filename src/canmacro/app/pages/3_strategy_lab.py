"""Strategy Lab page: build a strategy and test it, or read the registered example."""

import streamlit as st

from canmacro.app.components import builder, display, page, session
from canmacro.validation import registry

page.begin("Strategy Lab")
found = page.saved_results()
tested, config = page.strategy_results(), page.settings()
costs, meta, tests = found.meta["costs"], tested.meta, tested.strategy_tests
assert isinstance(costs, dict)

st.warning(display.SESSION_WARNING)
registered, own = st.columns(2)
counted = own.empty()  # filled last, so that it includes a test run just now
families = registry.read()["family"].value_counts()
registered.metric("Registered trials, all strategies", str(int(families.sum())))
registered.caption(display.families_note(families, config))
build, example = st.tabs(["Build a strategy", "Registered example: XIC above its average"])
with build:
    builder.show(config, costs, tested.strategy_periods)
with example:
    st.header("Test case: XIC above its moving average")
    st.write(display.TREND_RULE)
    st.info(display.REGISTERED_RULE)
    boxes, beside = st.columns([3, 2])
    beside.info(display.selection_note(tested.strategy_periods))
    for _, row in tests[tests["timing"] == "next_close"].iterrows():
        text = display.verdict_box(row, config.validation, config.costs.transaction_cost_bps)
        failed = "Fails:" in text
        (boxes.error if failed else boxes.success)(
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
    st.markdown(display.RISK_NOTE)
    panel = st.radio(
        "Panel",
        ["primary", "secondary"],
        format_func=str.capitalize,
        horizontal=True,
        key="example",
    )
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
        f"Net figures charge {costs['transaction_bps']:.0f} basis points per unit of one-way "
        f"turnover. Neither of these holds shorts. {display.short_note(costs)} "
        "Equal-weight sectors rebalance once a month."
    )
    st.caption(display.METRIC_NOTE)
    st.subheader("Does execution timing matter?")
    st.markdown(display.TIMING_NOTE)
    st.table(display.timing_gap(found.references, ["portfolio", "panel"]), hide_index=True)
    st.subheader("Calendar-year returns before costs")
    st.dataframe(found.calendar_years.set_index("year").style.format("{:.1f}%"))
counted.metric("Trials this session (not persisted)", str(session.count()))
page.end()
