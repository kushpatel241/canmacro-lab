"""Wording and tables for strategies built in the Strategy Lab."""

import numpy as np
import pandas as pd

from canmacro.app.components import display
from canmacro.backtest.strategy import Basis, Strategy
from canmacro.config import Config, ValidationConfig
from canmacro.live.expected import Expected
from canmacro.validation import deflated_sharpe, lab, metrics

TRIGGERS = {
    "regime": "A macro regime",
    "event": "A macro event",
    "above_average": "Price above its moving average",
    "below_average": "Price below its moving average",
    "rsi_above": "RSI(14) above the high level",
    "rsi_below": "RSI(14) below the low level",
    "momentum_rank": "12-1 month momentum rank",
}
OTHERWISE = {
    "cash": "Cash",
    "benchmark": "XIC",
    "sectors": "The same sectors, held long",
}
WHY = (
    "**Nothing built on this page can be validated here.** The trial count behind the Deflated "
    "Sharpe is borrowed from other strategies, so here it is a diagnostic, not a "
    "verdict. You have also seen the whole history, so even the later months are not truly unseen. "
    "A strategy is only validated once a script has registered it and rerun it. Until then the "
    "answer can only be *fails* or *not validated*."
)
SESSION_RULE = (
    "**Rule used below: session strategy.** Two tests decide, the bootstrap and PBO. The Deflated "
    "Sharpe is a diagnostic, because its trial count is borrowed. The answer can only be *fails* "
    "or *not validated*. A registered strategy is judged by all three tests."
)
BUILD_NOTE = (
    "Signals are read at the last close of each month and traded at the next day's close. The "
    "portfolio rebalances once a month and drifts in between. Cash earns the Bank of Canada "
    "overnight rate. Only sector ETFs, XIC and cash can be held, with no borrowing to invest."
)
FABER = "https://papers.ssrn.com/sol3/papers.cfm?abstract_id=962461"
AVERAGE_NOTE = (
    f"The 10-month average is the usual monthly form of the 200-day rule ([Faber, 2007]({FABER})). "
    "It averages the last ten month-end closes. The two are close but do not always agree."
)
BASIS_NOTES: dict[Basis, str] = {
    "daily": (
        "**Data in use: daily returns.** This is the full version, which runs only on a computer "
        "that holds the daily file. The public app uses monthly returns, so its results differ "
        "from these."
    ),
    "monthly": (
        "**Data in use: monthly returns.** Results here differ from the full version, which uses "
        "daily returns and runs only on the project owner's computer. The 50-day average and RSI "
        "are not offered, because they need daily prices, which may not be redistributed."
    ),
}


def basis_note(basis: Basis) -> str:
    return BASIS_NOTES[basis]


def triggers(basis: Basis) -> dict[str, str]:
    return {k: v for k, v in TRIGGERS.items() if basis == "daily" or not k.startswith("rsi")}


def count_note(basis: Basis) -> str:
    modes = " in both execution modes" if basis == "daily" else ""
    return (
        f"Each test runs five holding periods on every available panel{modes}, and each of those "
        "counts as a trial."
    )


def holding(months: int, trigger: str) -> str:
    if months == 1:
        return "1 month" if trigger == "event" else "Until the trigger is off (checked monthly)"
    return f"{months} months after the trigger was last on"


def _setting(strategy: Strategy, config: Config) -> str:
    value, days = strategy.setting, config.validation.lab.rsi_days
    whose = "XIC's price" if strategy.watch == "benchmark" else "its own price"
    match strategy.trigger:
        case "regime":
            label = next(r.label for r in config.regimes.regimes if r.id == value)
            return f"the regime is {label}"
        case "event":
            name = next(e.name for e in config.events.events if e.id == value)
            return f'the month had this event: "{name}"'
        case "above_average" | "below_average":
            side = strategy.trigger.removesuffix("_average")
            unit = "day" if strategy.basis == "daily" else "month"
            return f"{whose} is {side} the {value}-{unit} average"
        case "rsi_above" | "rsi_below":
            side = strategy.trigger.removeprefix("rsi_")
            return f"the RSI({days}) of {whose} is {side} {value}"
        case _:
            return f"its 12-1 month momentum ranks in the top {value} of the chosen sectors"


def describe(strategy: Strategy, config: Config) -> str:
    """The strategy in words, so a result can be read without the widgets."""
    names = display.sector_names(config)
    held = ", ".join(
        f"{names[t]} {'cash' if w == 0 else f'{w:+.0%}'}" for t, w in strategy.weights.items()
    )
    return (
        f"**When** {_setting(strategy, config)}: {held}. **Otherwise:** "
        f"{OTHERWISE[strategy.otherwise].replace('Cash', 'cash').replace('The', 'the')}. "
        f"**Holding period:** {holding(strategy.hold_months, strategy.trigger).lower()}. "
        f"**Costs:** {strategy.transaction_cost_bps:.0f} basis points."
    )


def verdict_box(
    test: pd.Series, bps: float, dsr: deflated_sharpe.Deflated | None, marks: ValidationConfig
) -> str:
    """May only say that a strategy fails or is not validated."""
    diagnostic = "n/a" if dsr is None else f"{dsr.probability:.2f}"
    pbo = "n/a" if pd.isna(test["pbo"]) else f"{test['pbo']:.2f}"
    answer = lab.session_verdict(test, marks)
    text = (
        "*Session strategy: two tests decide, and the Deflated Sharpe does not.*\n\n"
        f"In-sample Sharpe {test['in_sample_sharpe']:.2f} → out-of-sample "
        f"{test['out_of_sample_gross']:.2f}. After {bps:.0f}bp costs: "
        f"{test['out_of_sample_net']:.2f}. XIC had {test['benchmark_in_sample']:.2f} and "
        f"{test['benchmark_out_of_sample']:.2f}. PBO = {pbo}. DSR vs benchmark = {diagnostic} "
        f"(diagnostic only). **Verdict: {answer}.**\n\n"
    )
    missed = [f"- Fails: {reason}." for reason in lab.failures(test, marks)]
    if missed:
        return text + "\n".join(missed)
    return text + (
        "The two tests that apply here did not rule it out. That is not evidence that it works: a "
        "script has to register it and rerun it first."
    )


def deflated(
    borrowed: dict[str, deflated_sharpe.Deflated | None],
    total: dict[str, deflated_sharpe.Deflated | None],
) -> pd.DataFrame:
    """What the diagnostic rests on, with the borrowed and the session trials kept apart."""
    rows = []
    for against in ("benchmark", "cash"):
        first, second = borrowed[against], total[against]
        for title, found in (("Borrowed trials only", first), ("With this session", second)):
            line = {"Measure": f"DSR vs {against}", "Trials used": title}
            if found is None or first is None:
                rows.append(line | {"Result": "n/a: the returns never differ"})
                continue
            extra = found.trials - first.trials
            rows.append(
                line
                | {
                    "Borrowed N": str(first.trials),
                    "Session N": str(extra),
                    "Total N": str(found.trials),
                    "Its Sharpe": f"{found.sharpe:.2f}",
                    "Expected from luck": f"{found.threshold:.2f}",
                    "Result": f"{found.probability:.2f}",
                }
            )
    return pd.DataFrame(rows).fillna("")


def comparison(test: pd.Series) -> str:
    """The bootstrap result in words."""
    if pd.isna(test["p_value"]):
        return "**Against XIC, later months:** its returns never varied, so there is no comparison."
    low, high = test["difference_low"], test["difference_high"]
    clear = "" if low > 0 or high < 0 else ", not distinguishable from zero in this sample"
    return (
        f"**Against XIC, later months after costs:** Sharpe ratio difference "
        f"{test['difference']:+.2f} (95% interval {low:+.2f} to {high:+.2f}{clear}), "
        f"p = {test['p_value']:.3f}."
    )


DRAWDOWN_ON_CHART = "Monthly data misses falls inside a month, so real falls were deeper."
DRAWDOWN_WARNING = (
    "**Maximum drawdown is understated here.** Monthly data misses the low points inside a month. "
    "In the reference case, all four sectors held equally since 2012, it shows -29% where daily "
    "data shows -43%: 14 points too mild. Calmar divides by the same figure, so it looks too good."
)

DAILY_NOTE = (
    "Daily figures come from the published backtest of the live rule, which also covers XIC and "
    "the equal-weight portfolio. They are shown where the periods and costs match. A strategy you "
    "build here has no daily figure, so expect its real worst fall to be deeper than the one shown."
)


def daily_drawdowns(
    result: lab.Result, strategy: Strategy, published: Expected, rule: Strategy
) -> pd.Series:
    """Worst falls in daily data, in the order of `result.metrics`, and NaN where none is published.

    The published run is the live rule's. It also holds XIC and the equal-weight portfolio, which
    are the same for every strategy that is tested over the same periods.
    """
    panel = str(result.test["panel"])
    known = published.tests[published.tests["panel"] == panel]
    # Monthly samples start and end on trade days, so the split may fall a day or so later.
    if known.empty or any(
        abs(pd.Timestamp(str(known[key].iloc[0])) - pd.Timestamp(str(result.test[key])))
        > pd.Timedelta(days=5)
        for key in ("opened", "split")
    ):
        return pd.Series(np.nan, index=result.metrics.index)
    keys = ["sample", "portfolio", "costs"]
    daily = published.metrics[published.metrics["panel"] == panel].set_index(keys)["max_drawdown"]
    found = daily.reindex(pd.MultiIndex.from_frame(result.metrics[keys])).to_numpy()
    same_rule = strategy.model_copy(update={"basis": rule.basis}) == rule
    same_costs = strategy.transaction_cost_bps == rule.transaction_cost_bps
    valid = (result.metrics["portfolio"] != "Strategy") | same_rule
    valid &= (result.metrics["costs"] == "gross") | same_costs
    return pd.Series(found, index=result.metrics.index).where(valid)


def worst_falls(result: lab.Result, daily: pd.Series) -> dict[str, float]:
    """The published daily worst falls over the whole period, for the lines on the chart."""
    whole = result.metrics["sample"] == "Whole period"
    found = {}
    # XIC is bought once, so costs do not change its worst fall.
    for name, portfolio, costs in (
        ("XIC", "XIC buy and hold", "gross"),
        ("Strategy", "Strategy", "net"),
    ):
        rows = result.metrics
        value = daily[whole & (rows["portfolio"] == portfolio) & (rows["costs"] == costs)]
        if value.notna().any():
            found[name] = float(value.iloc[0])
    return found


def monthly_measures(found: pd.DataFrame, daily: pd.Series) -> pd.DataFrame:
    """The metrics table with the monthly drawdown marked and the daily one beside it."""
    shown, title = measures(found), display.METRICS["max_drawdown"][0]
    place = list(shown.columns).index(title)
    beside = ["not published" if pd.isna(v) else f"{v:.1f}%" for v in daily]
    shown.insert(place + 1, f"{title}, daily data", beside)
    return shown.rename(columns={title: f"⚠ {title}, monthly data (understated)"})


def measures(found: pd.DataFrame) -> pd.DataFrame:
    """Every metric, gross and net, by sample."""
    return pd.DataFrame(
        {
            "Sample": r["sample"],
            "Portfolio": r["portfolio"],
            "Costs": r["costs"].capitalize(),
            **{
                title: "n/a" if pd.isna(r[key]) else form.format(r[key])
                for key, (title, form) in display.METRICS.items()
            },
        }
        for _, r in found.iterrows()
    )


def timing(found: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Portfolio": r["portfolio"],
            "Execution": display.MODES[r["timing"]].replace("not achievable, ", ""),
            "CAGR": f"{r['cagr']:.2f}%",
            "Sharpe": f"{r['sharpe']:.2f}",
        }
        for _, r in found.iterrows()
    )


def holding_periods(found: pd.DataFrame, strategy: Strategy) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Holding period": holding(int(r["hold_months"]), strategy.trigger)
            + (" ← yours" if r["hold_months"] == strategy.hold_months else ""),
            "CAGR": f"{r['cagr']:.1f}%",
            "XIC's CAGR": f"{r['benchmark']:.1f}%",
            "Sharpe": "n/a" if pd.isna(r["sharpe"]) else f"{r['sharpe']:.2f}",
        }
        for _, r in found.iterrows()
    )


def exposure_note(paths: pd.DataFrame, periods: int) -> str:
    gross, net = paths["gross_exposure"].dropna(), paths["net_exposure"].dropna()
    return (
        f"Average gross exposure {100 * gross.mean():.0f}%, average net {100 * net.mean():.0f}%, "
        f"net between {100 * net.min():.0f}% and {100 * net.max():.0f}%. A strategy that looks "
        "market-neutral but has net exposure far from zero is still a bet on the market. Annual "
        f"figures use the square root of {periods} "
        f"{'months' if periods == metrics.MONTHS else 'trading days'}."
    )
