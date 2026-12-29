"""Publish the live rule's backtest and the prediction it leads to. Run before the first signal."""

import sys
from datetime import date

import numpy as np
import pandas as pd
from export_lab_series import fetch
from register_strategies import judge, report

from canmacro.app.components import display, lab_view, live_view
from canmacro.config import ROOT, Config, load_config
from canmacro.data import DataError
from canmacro.data.report import table, write_section
from canmacro.features import study
from canmacro.live import expected, sharper, signals
from canmacro.validation import market, registry

REPORT = ROOT / "data" / "live_backtest.md"


def markdown(frame: pd.DataFrame) -> str:
    return table([str(c) for c in frame.columns], frame.to_numpy().tolist())


def sharper_predictions(
    config: Config, data: market.Market, gaps: pd.Series, first: pd.Timestamp
) -> dict[str, object]:
    """The signal path and the tracking error, by the method in PREREGISTRATION.md, section 11.

    `gaps` are the backtest's daily returns minus XIC's.
    """
    live, seed, resamples = config.live, config.costs.random_seed, config.validation.resamples
    months = study.load().months
    regimes = pd.Series(months["regime"].to_numpy(), pd.DatetimeIndex(months["month_end"]))
    days = pd.DatetimeIndex(data.signals.prices.index)
    acted = pd.DatetimeIndex(regimes.index).to_period("M") + 1  # the month after each reading
    lengths = pd.Series(days.to_period("M").value_counts().reindex(acted).to_numpy(), regimes.index)
    lengths.iloc[-1] = lengths.iloc[:-1].median()  # this month is not over yet
    if lengths.isna().any() or regimes.index[0] > first:
        raise DataError("the saved regimes and the prices do not cover the same months")
    wanted = str(signals.chosen(config).setting)
    horizons, least = live.sharper.path_days, live.min_active_days
    path, run, enough = sharper.signal_path(
        regimes, lengths.astype(int), wanted, horizons, resamples, seed, least
    )
    away = gaps[gaps.abs() > 1e-9]
    error, block = sharper.tracking_error(away, live.sharper.away_days, resamples, seed)
    return {
        "fixed_on": date.today().isoformat(),
        "signal_path": {
            "regime": str(regimes.iloc[-1]),
            "read_at": f"{regimes.index[-1]:%Y-%m-%d}",
            "months": len(regimes),
            "past_share": round(float(100 * (regimes == wanted).mean()), 2),
            "judged_on_day": sharper.resolves(path, live.sharper.widest_path),
            "chance_of_enough_days": dict(zip(map(str, horizons), enough, strict=True)),
            "block_months": round(run, 1),
            "ranges": sharper.table(path),
        },
        "tracking_error": {
            "days_away": len(away),
            "backtest_away": round(float(sharper.yearly(away.to_numpy())), 4),
            "backtest_all_days": round(float(sharper.yearly(gaps.to_numpy())), 4),
            "block_days": round(block, 1),
            "ranges": sharper.table(error),
        },
        "resamples": resamples,
        "seed": seed,
        "input_hash": data.input_hash,
    }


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
    two = sharper_predictions(config, data, paths["strategy"] - paths["benchmark"], paths.index[0])
    found = expected.Expected(path, pd.DataFrame(tests), measured, meta, two)
    expected.save(found)
    parts = [report(strategy, tests, config, data), "## The predictions", live_view.PLAIN]
    parts += [live_view.found(found), "### 1. Value against XIC"]
    parts += [live_view.prediction(found, config), live_view.strength(found, config)]
    parts += ["### 2. Signal path", live_view.signal_path(found, config)]
    parts += [markdown(live_view.path_ranges(found))]
    parts += ["### 3. Tracking error against XIC", live_view.tracking_error(found, config)]
    parts += [markdown(live_view.error_ranges(found)), live_view.CHANCE]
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
