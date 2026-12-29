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
    return f"""# Strategy tests: XIC above its moving average

> {display.DISCLAIMER}

Data as of {meta["data_as_of"]}, input hash `{meta["input_hash"]}`, seed {meta["seed"]},
{meta["resamples"]:,} bootstrap resamples, {meta["trials"]} registered trials. The rule, the 30
lookbacks and the pass marks were fixed in PREREGISTRATION.md, section 5, before this was run.

{display.TREND_RULE}

{boxes}

{display.TIMING_NOTE} {display.PRICE_SIGNAL_NOTE}

## In-sample against out-of-sample

{markdown(display.degradation(tests))}

{display.WALK_NOTE}

## Is it better than holding XIC?

{markdown(display.sharpe_evidence(tests))}

Out-of-sample and after costs, with 95% bootstrap intervals.

## Overfitting and luck

{markdown(display.overfitting(tests))}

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
