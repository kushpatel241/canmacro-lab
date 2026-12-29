"""The strategy builder: widgets, tests, and results for the last strategy tested."""

from typing import Any

import pandas as pd
import streamlit as st
from pydantic import ValidationError

from canmacro.app.components import charts, display, lab_view, session
from canmacro.backtest.strategy import Basis, Strategy
from canmacro.config import Config
from canmacro.data import DataError
from canmacro.live import expected, signals
from canmacro.validation import assessment, deflated_sharpe, lab, market, registry

CURRENT = "lab_strategy"
AGAINST: tuple[registry.Against, ...] = ("benchmark", "cash")


@st.cache_data(ttl=12 * 3600, max_entries=60, show_spinner="Running the tests…")
def evaluate(
    text: str,
    panel: str,
    resamples: int,
    input_hash: str,
    _config: Config,
    _data: market.Market | market.Monthly,
) -> lab.Result:
    """Cached on the strategy itself and on the data it was run with."""
    strategy = Strategy.model_validate_json(text)
    return lab.run(strategy, panel, _config, _data, resamples)


@st.cache_data(ttl=3600, show_spinner=False)
def _series() -> market.Market | market.Monthly:
    return market.read()


def _trigger(config: Config, sectors: int, basis: Basis) -> dict[str, Any]:
    marks, offered = config.validation.lab, lab_view.triggers(basis)
    kind = st.selectbox("When", list(offered), format_func=lambda k: offered[k], key="trigger")
    chosen: dict[str, Any] = {"basis": basis, "trigger": kind}
    if kind == "regime":
        labels = {r.id: r.label for r in config.regimes.regimes}
        chosen["setting"] = st.selectbox(
            "Regime", list(labels), format_func=lambda k: labels[k], key="regime"
        )
    elif kind == "event":
        events = {e.id: e for e in config.events.events}
        pick = st.selectbox(
            "Event", list(events), format_func=lambda k: events[k].name, key="event"
        )
        if note := events[pick].ui_note:
            st.caption(note)
        chosen["setting"] = pick
    elif kind == "momentum_rank":
        st.caption(
            "Ranks the chosen sectors by return from twelve months ago to one month ago, and "
            "turns each one on while it is near the top."
        )
        chosen["setting"] = st.selectbox(
            "Top ranks that count", list(range(1, max(sectors, 2))), key="rank"
        )
    else:
        if kind.startswith("rsi"):
            chosen["setting"] = marks.rsi_high if kind == "rsi_above" else marks.rsi_low
            st.caption(f"The level is {chosen['setting']}, read at the last close of the month.")
        elif basis == "monthly":
            chosen["setting"] = marks.average_months
            st.caption(lab_view.AVERAGE_NOTE)
        else:
            chosen["setting"] = st.radio(
                "Average over",
                marks.average_days,
                format_func=lambda d: f"{d} days",
                horizontal=True,
                key="average",
            )
        chosen["watch"] = st.radio(
            "Whose price",
            ["each", "benchmark"],
            format_func=lambda w: "Each sector's own" if w == "each" else "XIC's, for all sectors",
            horizontal=True,
            key="watch",
        )
    return chosen


def _form(config: Config, basis: Basis) -> Strategy | None:
    """Every widget. Returns a strategy only when the button is pressed and it is valid."""
    names, sectors = display.sector_names(config), config.sectors
    options = [sectors.sectors[s].ticker for s in sectors.panels.secondary.sectors]
    default = [sectors.sectors[s].ticker for s in sectors.panels.primary.sectors]
    left, right = st.columns(2)
    with right:
        chosen = st.multiselect(
            "Sectors", options, default, format_func=lambda t: names[t], key="sectors"
        )
        if not set(chosen) <= set(default):
            st.caption("Utilities is only in the secondary panel, so only that panel is tested.")
        mode = st.radio(
            "Response while the trigger is on",
            ["Long, short or cash", "Weights"],
            horizontal=True,
            key="mode",
        )
        stances: dict[str, Any] = {}
        weights: dict[str, float] = {}
        for ticker in chosen:
            if mode == "Weights":
                weights[ticker] = (
                    st.number_input(
                        f"{names[ticker]}, % of the portfolio (negative is short)",
                        -100,
                        100,
                        100 // len(chosen),
                        5,
                        key=f"weight {ticker}",
                    )
                    / 100
                )
            else:
                stances[ticker] = st.segmented_control(
                    names[ticker],
                    ["long", "short", "cash"],
                    default="long",
                    required=True,
                    format_func=str.capitalize,
                    key=f"stance {ticker}",
                )
        if mode == "Weights":
            st.caption("Whatever is left is cash. Above 100% in total is refused, not scaled down.")
        else:
            st.caption("Each sector gets an equal share of the portfolio.")
    with left:
        rest = _trigger(config, len(chosen), basis)
        rest["otherwise"] = st.radio(
            "While the trigger is off, hold",
            list(lab_view.OTHERWISE),
            format_func=lambda o: lab_view.OTHERWISE[o],
            horizontal=True,
            key="otherwise",
        )
        rest["hold_months"] = st.selectbox(
            "Holding period",
            config.validation.lab.hold_months,
            format_func=lambda h: lab_view.holding(h, rest["trigger"]),
            key="hold",
        )
        low, high = config.costs.transaction_cost_bps_range
        rest["transaction_cost_bps"] = float(
            st.slider(
                "Transaction cost, basis points per unit traded",
                int(low),
                int(high),
                int(config.costs.transaction_cost_bps),
                key="costs",
            )
        )
    st.caption(lab_view.BUILD_NOTE)
    if not st.button("Test this strategy", type="primary", key="test"):
        return None
    try:
        if mode == "Weights":
            return Strategy.from_weights(weights, config.costs.max_gross_exposure, **rest)
        return Strategy.from_stances(stances, **rest)
    except ValidationError as error:
        st.error(f"Not tested: {error.errors()[0]['msg'].removeprefix('Value error, ')}.")
    except ValueError as error:
        st.error(f"Not tested: {error}.")
    return None


def _diagnostics(
    result: lab.Result, panel: str
) -> tuple[dict[str, deflated_sharpe.Deflated | None], dict[str, deflated_sharpe.Deflated | None]]:
    """The Deflated Sharpe Ratios on the borrowed trials alone, and with this session's."""
    registered = registry.everything()
    borrowed, total = {}, {}
    for against in AGAINST:
        returns, periods = result.returns[against], result.periods
        alone = float(registered.sharpes(panel, against).std(ddof=1))
        borrowed[str(against)] = deflated_sharpe.deflate_borrowed(
            returns, alone, registered.count, periods
        )
        total[str(against)] = deflated_sharpe.deflate_borrowed(
            returns,
            session.spread(panel, against),
            registered.count + session.count(),
            periods,
        )
    return borrowed, total


def _daily_drawdowns(result: lab.Result, strategy: Strategy, config: Config) -> pd.Series:
    try:
        published = expected.load()
    except DataError:
        return pd.Series(float("nan"), index=result.metrics.index)
    return lab_view.daily_drawdowns(result, strategy, published, signals.chosen(config))


def show(config: Config, costs: dict[str, float], periods: pd.DataFrame) -> None:
    st.markdown(lab_view.WHY)
    try:
        data = _series()
    except DataError as error:
        st.info(
            f"**Strategies cannot be tested here:** {error}. The app never downloads data itself. "
            "The registered example in the other tab still works."
        )
        return
    basis: Basis = "monthly" if isinstance(data, market.Monthly) else "daily"
    st.info(lab_view.basis_note(basis))
    fresh = _form(config, basis)
    if fresh is not None:
        st.session_state[CURRENT] = fresh.model_dump_json()
        session.note_strategy(fresh)
    if CURRENT not in st.session_state:
        st.info(f"Nothing has been tested yet. {lab_view.count_note(basis)}")
        return

    text: str = st.session_state[CURRENT]
    strategy = Strategy.model_validate_json(text)
    st.header("Last strategy tested")
    st.markdown(lab_view.describe(strategy, config))
    resamples = st.slider(
        "Bootstrap resamples",
        1000,
        5000,
        config.validation.lab.interactive_resamples,
        1000,
        key="resamples",
        help="Registered results always use 10,000.",
    )
    results: dict[str, lab.Result] = {}
    for panel in assessment.PANELS:
        if not lab.available(strategy, panel, config):
            st.info(f"**{panel.capitalize()} panel:** not tested. It has no prices for utilities.")
            continue
        try:
            results[panel] = evaluate(text, panel, resamples, data.input_hash, config, data)
        except (ValueError, DataError) as error:
            st.error(f"**{panel.capitalize()} panel:** could not be tested, because {error}.")
    # Everything is counted before anything is judged.
    for result in results.values():
        for trial in result.trials:
            session.note_trial(trial)
    if not results:
        return

    st.info(lab_view.SESSION_RULE)
    boxes, beside = st.columns([3, 2])
    beside.info(display.selection_note(periods))
    details = {}
    for panel, result in results.items():
        borrowed, total = _diagnostics(result, panel)
        details[panel] = lab_view.deflated(borrowed, total)
        test = result.test
        box = lab_view.verdict_box(
            test, strategy.transaction_cost_bps, total["benchmark"], config.validation
        )
        fails = lab.session_verdict(test, config.validation) == "fails"
        (boxes.error if fails else boxes.warning)(
            f"**{panel.capitalize()} panel, {test['opened']} to {test['last']}**\n\n{box}"
        )
    st.caption(
        f"Strategy data: {basis} returns to {data.as_of}, seed {config.costs.random_seed}, "
        f"{resamples:,} resamples, input hash {data.input_hash}. {lab_view.count_note(basis)}"
    )
    st.markdown(display.RISK_NOTE)
    for panel, result in results.items():
        st.markdown(f"{panel.capitalize()} panel. {lab_view.comparison(result.test)}")
    st.subheader("What the Deflated Sharpe rests on")
    for panel, table in details.items():
        st.markdown(f"**{panel.capitalize()} panel**")
        st.table(table, hide_index=True)
    st.caption(
        "Borrowed trials are every registered trial, whatever its strategy. The spread across "
        "trials never falls during a session, so testing more can only raise the bar."
    )

    panel = st.radio(
        "Panel", list(results), format_func=str.capitalize, horizontal=True, key="lab_panel"
    )
    shown = results.get(panel) or next(iter(results.values()))
    st.plotly_chart(charts.equity(shown.paths, str(shown.test["split"])), key="equity")
    daily = _daily_drawdowns(shown, strategy, config) if basis == "monthly" else None
    if daily is None:
        st.plotly_chart(charts.drawdown(shown.paths), key="drawdown")
    else:
        warning, known = lab_view.DRAWDOWN_ON_CHART, lab_view.worst_falls(shown, daily)
        st.plotly_chart(charts.drawdown(shown.paths, warning, known), key="drawdown")
    st.plotly_chart(charts.exposure(shown.paths), key="exposure")
    st.caption(lab_view.exposure_note(shown.paths, shown.periods))
    if strategy.shorts:
        st.markdown(f"**Shorts:** {display.short_note(costs)}")
    st.subheader("All metrics")
    if daily is None:
        st.table(lab_view.measures(shown.metrics), hide_index=True)
    else:
        st.warning(lab_view.DRAWDOWN_WARNING)
        st.table(lab_view.monthly_measures(shown.metrics, daily), hide_index=True)
        st.caption(lab_view.DAILY_NOTE)
    st.caption(display.METRIC_NOTE if basis == "daily" else display.MONTHLY_METRIC_NOTE)
    st.subheader("Every holding period that was run")
    st.table(lab_view.holding_periods(shown.holding, strategy), hide_index=True)
    st.caption("After costs, whole period. Picking the best line afterwards is overfitting.")
    if basis == "daily":
        st.subheader("Does execution timing matter?")
        st.markdown(display.TIMING_NOTE)
        st.table(lab_view.timing(shown.timing), hide_index=True)
    st.subheader("Why these sectors might respond")
    names = display.sector_names(config)
    for sector in config.sectors.sectors.values():
        if sector.ticker in strategy.slots:
            with st.expander(names[sector.ticker]):
                for m in sector.mechanisms:
                    st.markdown(f"- **{m.driver}** ({m.direction}): {m.mechanism}")
    st.subheader("Getting a real verdict")
    st.markdown(
        "This file holds **every** strategy you tested in this session, not only the last one, so "
        "that the trial count stays honest. `scripts/register_strategies.py` registers all of "
        "them and then judges each one."
    )
    st.download_button(
        "Download this session's strategies",
        session.export(),
        "strategies.json",
        "application/json",
    )
