"""Publish the live rule's backtest and the prediction it leads to. Run before the first signal."""

import sys
from datetime import date

import numpy as np
import pandas as pd
from export_lab_series import fetch
from register_strategies import judge, report

from canmacro.app.components import display, lab_view, live_view
from canmacro.config import ROOT, load_config
from canmacro.data.report import table, write_section
from canmacro.live import expected, signals
from canmacro.validation import registry

REPORT = ROOT / "data" / "live_backtest.md"


def markdown(frame: pd.DataFrame) -> str:
    return table([str(c) for c in frame.columns], frame.to_numpy().tolist())


def main() -> int:
    config = load_config()
    strategy, live = signals.chosen(config), config.live
    signals.require_registered(strategy, config)
    if signals.read():
        sys.exit("The live record has started, so its prediction can no longer change.")
    data, marks, seed = fetch(), config.validation, config.costs.random_seed
    ((_, tests, results),) = judge([strategy], config, data, registry.PATH)
    prediction = expected.predict(tests, marks)

    result = next(r for r in results if r.test["panel"] == live.panel)
    paths = result.paths[["strategy", "benchmark"]].pct_change().dropna()
    gaps = np.log1p(paths["strategy"]) - np.log1p(paths["benchmark"])
    days, resamples = live.checkpoints[-1], marks.resamples
    own = expected.own_range(paths["strategy"], days, resamples, seed)
    relative, block = expected.relative_range(
        gaps, prediction == "within noise", days, resamples, seed
    )
    meta: dict[str, object] = {
        "strategy_id": signals.identity(strategy),
        "fixed_on": date.today().isoformat(),
        "prediction": prediction,
        "panel": live.panel,
        "backtest_from": str(result.test["opened"]),
        "backtest_to": str(result.test["last"]),
        "yearly_gap": round(float(100 * np.expm1(252 * gaps.mean())), 4),
        "years_to_detect": expected.years_to_detect(gaps, relative),
        "detectable_gap": round(expected.detectable_gap(relative), 1),
        "active_share": round(float(100 * (gaps.abs() > 1e-9).mean()), 2),
        "block_days": round(block, 1),
        "resamples": resamples,
        "seed": seed,
        "input_hash": data.input_hash,
    }
    path = own.drop(columns="spread").join(relative.drop(columns="spread").add_prefix("relative_"))
    measured = pd.concat([r.metrics.assign(panel=r.test["panel"]) for r in results])
    found = expected.Expected(path, pd.DataFrame(tests), measured, meta)
    expected.save(found)
    parts = [report(strategy, tests, config, data), "## The prediction", live_view.found(found)]
    parts += [live_view.prediction(found, config), live_view.strength(found, config)]
    for one in results:
        parts += [
            f"## {str(one.test['panel']).capitalize()} panel in full",
            markdown(lab_view.measures(one.metrics)),
            markdown(lab_view.holding_periods(one.holding, strategy)),
            "After costs, whole period, for every holding period that was registered.",
            markdown(lab_view.timing(one.timing)),
            display.TIMING_NOTE,
        ]
    write_section(REPORT, "live rule", "\n\n".join(parts))
    print(f"Prediction: {prediction}. Saved {REPORT} and {expected.FOLDER}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
