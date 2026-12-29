"""Register strategies built in the app, then judge them.

    python scripts/register_strategies.py strategies.json

The file comes from the Strategy Lab page and holds every strategy tried in a session. All of them
are added to data/trials.parquet for good before any is judged, so the count cannot leave out the
attempts that failed. This is the only place where such a strategy can get a verdict, and all three
tests decide it: the bootstrap, PBO and the Deflated Sharpe Ratio against the benchmark.
"""

import argparse
import hashlib
import json
import logging
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path

import pandas as pd
from export_lab_series import fetch

from canmacro.app.components import display, lab_view
from canmacro.backtest.strategy import Strategy
from canmacro.config import ROOT, Config, load_config
from canmacro.data.report import table, write_section
from canmacro.validation import assessment, deflated_sharpe, lab, market, registry

REPORT = ROOT / "data" / "lab_strategies.md"


def read(path: Path) -> list[Strategy]:
    found = [Strategy.model_validate(x) for x in json.loads(path.read_text(encoding="utf-8"))]
    if not found:
        raise ValueError(f"{path} holds no strategies")
    return found


def judge(
    strategies: Sequence[Strategy], config: Config, data: market.Market, path: Path
) -> list[tuple[Strategy, list[pd.Series], list[lab.Result]]]:
    """Run everything, register everything, and only then work out any verdict."""
    marks, runs = config.validation, []
    versions: dict[str, market.Market | market.Monthly] = {
        "daily": data,
        "monthly": market.to_monthly(data, config),
    }
    for strategy in strategies:
        panels = [p for p in assessment.PANELS if lab.available(strategy, p, config)]
        results = [
            lab.run(strategy, p, config, versions[strategy.basis], marks.resamples) for p in panels
        ]
        runs.append((strategy, results))
    registry.record([t for _, results in runs for r in results for t in r.trials], path)
    counted = registry.family(marks.lab.family, path)
    judged = []
    for strategy, results in runs:
        rows = []
        for result in results:
            row = result.test.copy()
            for against in ("benchmark", "cash"):
                returns, panel = result.returns[against], str(row["panel"])
                # Returns that never differ from what they are compared with show no skill.
                row[f"{against}_probability"] = (
                    0.0
                    if returns.std(ddof=1) <= 1e-12
                    else deflated_sharpe.deflate(
                        returns, counted, panel, against, result.periods
                    ).probability
                )
                row[f"{against}_trials"] = counted.count
            row["verdict"] = assessment.verdict(row, marks)
            rows.append(row)
        judged.append((strategy, rows, results))
    return judged


def report(
    strategy: Strategy, rows: Sequence[pd.Series], config: Config, data: market.Market
) -> str:
    boxes = "\n\n".join(
        f"**{r['panel'].capitalize()} panel, {r['opened']} to {r['last']}.** "
        + display.verdict_box(r, config.validation, strategy.transaction_cost_bps)
        for r in rows
    )
    evidence = table(
        ["Panel", "Sharpe minus XIC's, later months", "p-value", "Trials (N)"],
        [
            [
                r["panel"].capitalize(),
                "{:+.2f} ({:+.2f} to {:+.2f})".format(
                    *(r[k] for k in ("difference", "difference_low", "difference_high"))
                ),
                f"{r['p_value']:.3f}",
                r["benchmark_trials"],
            ]
            for r in rows
        ],
    )
    costs = {
        "borrow_percent": 100 * config.costs.borrow_cost_annual,
        "short_rebate_percent": 100 * config.costs.short_rebate_share,
    }
    shorts = f"\n\n{display.short_note(costs)}" if strategy.shorts else ""
    return f"""## Registered {date.today().isoformat()}

> {display.DISCLAIMER}

{lab_view.describe(strategy, config)}

{lab_view.basis_note(strategy.basis)}

Data as of {data.as_of}, input hash `{data.input_hash}`, seed {config.costs.random_seed},
{config.validation.resamples:,} bootstrap resamples.

{boxes}

{evidence}

{display.RISK_NOTE}{shorts}"""


def main(arguments: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("file", type=Path, help="strategies.json from the Strategy Lab page")
    chosen = parser.parse_args(arguments)
    config, data = load_config(), fetch()
    for strategy, rows, _ in judge(read(chosen.file), config, data, registry.PATH):
        key = hashlib.sha256(strategy.model_dump_json().encode()).hexdigest()[:12]
        write_section(REPORT, key, report(strategy, rows, config, data))
        for row in rows:
            print(f"{key} {row['panel']}: {row['verdict']}")
    print(f"Saved {REPORT}. Commit it together with data/trials.parquet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
