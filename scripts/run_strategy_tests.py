"""Run the preregistered strategy through every honest test, then save the results and a report.

Every configuration it evaluates is added to data/trials.parquet for good.
"""

import logging
import sys
from datetime import date

import pandas as pd

from canmacro.app.components import display
from canmacro.config import ROOT, Config, load_config, load_local_env
from canmacro.data import equities, loaders
from canmacro.data.report import table, write_section
from canmacro.validation import assessment

REPORT = ROOT / "data" / "strategy_tests.md"


def markdown(frame: pd.DataFrame) -> str:
    return table([str(c) for c in frame.columns], frame.to_numpy().tolist())


def report(found: assessment.Assessment, config: Config) -> str:
    meta, tests, marks = found.meta, found.strategy_tests, config.validation
    governing = tests[tests["timing"] == "next_close"]
    boxes = "\n\n".join(
        f"**{row['panel'].capitalize()} panel, {row['opened']} to {row['last']}.** "
        + display.verdict_box(row, marks, config.costs.transaction_cost_bps)
        for _, row in governing.iterrows()
    )
    panels = "\n\n".join(
        f"### {panel.capitalize()} panel\n\n"
        f"{markdown(display.sample_metrics(found.strategy_metrics, panel))}\n\n"
        f"{markdown(display.folds(found.strategy_folds, panel))}"
        for panel in assessment.PANELS
    )
    first = governing[governing["panel"] == "primary"].iloc[0]
    main, low, high = (
        f"{first[k]:.2f}" for k in ("out_of_sample_net", "sharpe_low", "sharpe_high")
    )
    why = "\n\n".join(
        display.periods_note(found.strategy_periods, panel) for panel in assessment.PANELS
    )
    return f"""# Strategy tests: XIC above its moving average

> {display.DISCLAIMER}

Data as of {meta["data_as_of"]}, input hash `{meta["input_hash"]}`, seed {meta["seed"]},
{meta["resamples"]:,} bootstrap resamples, {meta["trials"]} registered trials. The rule, the 30
lookbacks and the pass marks were fixed in PREREGISTRATION.md, section 5, before this was run. The
DSR vs benchmark was added after those results were seen (section 6).

{display.TREND_RULE}

{boxes}

{display.TIMING_NOTE} {display.PRICE_SIGNAL_NOTE}

## In-sample against out-of-sample

{markdown(display.degradation(tests))}

{display.WALK_NOTE}

### Why out-of-sample can look better than in-sample

{markdown(display.periods(found.strategy_periods))}

{why}

Out-of-sample beating in-sample can be a sign of a bug, such as a choice that uses later data. This
was checked. Separate code reproduced every yearly choice and the out-of-sample result, and a test
confirms that changing later returns never changes an earlier choice. The rise also appears in rules
where nothing is chosen, where that kind of bug is impossible. What 2008-09 does not explain is
small beside the uncertainty: the out-of-sample Sharpe ratio on the primary panel is {main} with a
95% interval of {low} to {high}, after costs.

Sharpe ratios in the table are before costs. In-sample figures average the training windows.

## Is it better than holding XIC?

{markdown(display.sharpe_evidence(tests))}

Out-of-sample and after costs, with 95% bootstrap intervals.

## Overfitting and luck

{markdown(display.overfitting(tests))}

{markdown(display.deflated(tests))}

{display.CASH_NOTE}

{display.TRIAL_NOTE}

## All metrics and every yearly choice

{panels}

{display.METRIC_NOTE}

## Every variant, after costs

{markdown(display.variants(found.strategy_variants))}
"""


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    load_local_env()
    config = load_config()
    rate = config.costs.risk_free_series
    prices = equities.load_prices(
        equities.PROVIDERS[config.sectors.price_provider],
        config.sectors.tickers(),
        config.corrections.corrections,
    )
    policy_rate = loaders.load(rate, config.series.series[rate], date.today())
    assessment.save(assessment.trend_family(config, prices, policy_rate))
    write_section(REPORT, "strategy", report(assessment.load(), config))
    print(f"Saved {assessment.RESULTS} and {REPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
