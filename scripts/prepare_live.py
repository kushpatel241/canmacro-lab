"""Save the range that the live record is compared with. Run once, before the first signal."""

import sys

from export_lab_series import fetch

from canmacro.config import load_config
from canmacro.live import expected, signals
from canmacro.validation import lab


def main() -> int:
    config = load_config()
    strategy = signals.chosen(config)
    signals.require_registered(strategy, config)
    if signals.read():
        sys.exit("The live record has started, so its expected range can no longer change.")
    data, marks, seed = fetch(), config.validation, config.costs.random_seed
    result = lab.run(strategy, config.live.panel, config, data, marks.resamples)
    returns = result.paths["strategy"].pct_change().dropna()
    path = expected.fan(returns, config.live.expected_days, marks.resamples, seed)
    meta = {
        "strategy_id": signals.identity(strategy),
        "panel": config.live.panel,
        "backtest_from": str(result.test["opened"]),
        "backtest_to": str(result.test["last"]),
        "resamples": marks.resamples,
        "seed": seed,
        "input_hash": data.input_hash,
    }
    expected.save(expected.Expected(path, meta))
    print(f"Saved the expected range in {expected.FOLDER}. Commit it before the first signal.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
