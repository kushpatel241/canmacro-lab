"""Write today's signal and add the finished days to the ledger.

    python scripts/generate_signal.py                    # GitHub Actions only
    python scripts/generate_signal.py --preview out.json # anywhere, without touching live/

Both files are worked out before either is written, so an error leaves nothing half done.
"""

import argparse
import datetime as dt
import json
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

import pandas as pd
from run_study import needed_series

from canmacro.backtest.strategy import Signals, Strategy
from canmacro.config import Config, load_config, load_local_env
from canmacro.data import equities, loaders
from canmacro.features import events, regimes
from canmacro.live import expected, ledger, signals

log = logging.getLogger("generate_signal")


def clock() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def fetch(config: Config, today: dt.date) -> tuple[dict[str, pd.Series], pd.DataFrame]:
    """Everything as it is known today, using the vintages archived up to today."""
    specs = config.series.series
    names = {*needed_series(config), config.costs.risk_free_series}
    macro = {n: loaders.load(n, specs[n], today) for n in sorted(names)}
    prices = equities.load_prices(
        equities.PROVIDERS[config.sectors.price_provider],
        config.sectors.tickers(),
        config.corrections.corrections,
    )
    return macro, prices


def ledger_text(
    strategy: Strategy,
    config: Config,
    macro: dict[str, pd.Series],
    prices: pd.DataFrame,
    found: list[dict[str, object]],
    before: str,
) -> str:
    benchmark, specs = config.sectors.benchmark.ticker, config.series.series
    start = pd.Timestamp(getattr(config.sectors.panels, config.live.panel).start)
    used = prices.loc[prices[benchmark].notna(), [benchmark, *strategy.slots]]
    used = used.loc[: str(found[-1]["date"])]
    days = pd.DatetimeIndex(used.index)
    episodes = [
        {"id": e.id, "date": d}
        for e in config.events.events
        if e.id == strategy.setting
        for d in events.detect(e, config.events, macro, specs, days)
    ]
    data = Signals(
        used.loc[start:],
        regimes.classify(config.regimes, macro, specs, days)["regime"],
        pd.DataFrame(episodes, columns=["id", "date"]),
    )
    rate = macro[config.costs.risk_free_series]
    rows = ledger.compute(signals.weights(found), strategy, data, rate, config)
    return ledger.extend(before, rows)


def main(arguments: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument(
        "--preview", type=Path, help="write the signal here and change nothing else"
    )
    parser.add_argument("--rule", type=Path, help="with --preview: a rule to show, as JSON")
    options = parser.parse_args(arguments)
    load_local_env()
    config, now = load_config(), clock()
    if options.preview:
        rule = json.loads(options.rule.read_text(encoding="utf-8")) if options.rule else None
        strategy = Strategy.model_validate(rule) if rule else signals.chosen(config)
    else:
        signals.require_actions()
        strategy = signals.chosen(config)
        signals.require_registered(strategy, config)
        if expected.load().meta["strategy_id"] != signals.identity(strategy):
            sys.exit("The expected range is for another rule. Run scripts/prepare_live.py")
    macro, prices = fetch(config, now.astimezone(signals.TORONTO).date())
    if options.preview:
        # A preview shows the newest trading day, whatever day it is run on.
        newest = prices[config.sectors.benchmark.ticker].dropna().index[-1]
        now = dt.datetime.combine(newest, signals.CLOSE, signals.TORONTO)
    try:
        signal = signals.build(strategy, config, macro, prices, now)
    except signals.NoTradingToday as reason:
        log.warning("No signal today: %s. A holiday, or the provider is late.", reason)
        return 0
    if options.preview:
        signal["note"] = f"PREVIEW, not a live signal. {signal['note']}"
        signal["generated_at"] = clock().isoformat(timespec="seconds")
        options.preview.write_text(json.dumps(signal, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {options.preview}. Nothing in live/ was changed.")
        return 0
    earlier = signals.read()
    last_start = config.live.sharper.start_by
    if not earlier and str(signal["date"]) > last_start.isoformat():
        sys.exit(f"The predictions held for a start by {last_start}. Run scripts/prepare_live.py")
    if earlier and earlier[-1]["date"] == signal["date"]:
        print(f"The signal of {signal['date']} is already saved, so nothing was changed.")
        return 0
    if earlier and earlier[0]["strategy"] != signal["strategy"]:
        sys.exit("config/live.yaml no longer holds the rule the live record started with.")
    before = ledger.PATH.read_text(encoding="utf-8")
    text = ledger_text(strategy, config, macro, prices, [*earlier, signal], before)
    path = signals.save(signal)
    ledger.save(text)
    print(f"Saved {path.name} and {len(text.splitlines()) - len(before.splitlines())} ledger rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
