"""Save the return series that the Strategy Lab reads, so the app never fetches data.

The daily file stays on this computer. The monthly one is committed and used by the public app.
"""

import logging
import sys
from datetime import date

import pandas as pd

from canmacro.config import load_config, load_local_env
from canmacro.data import equities, loaders
from canmacro.features import study
from canmacro.validation import market


def fetch() -> market.Market:
    """Everything a strategy needs, up to the date of the saved study. For scripts only."""
    load_local_env()
    config, saved = load_config(), study.load()
    last = pd.Timestamp(str(saved.meta["data_as_of"]))
    prices = equities.load_prices(
        equities.PROVIDERS[config.sectors.price_provider],
        config.sectors.tickers(),
        config.corrections.corrections,
    )
    # The benchmark's own trading days are the calendar.
    prices = prices.loc[prices[config.sectors.benchmark.ticker].notna()].loc[:last]
    rate = config.costs.risk_free_series
    policy_rate = loaders.load(rate, config.series.series[rate], date.today()).loc[:last]
    # The hash covers every fund, as in the other reports. The app only needs the panel funds.
    whole = market.build(saved, prices, policy_rate)
    used = prices[config.sectors.tickers(optional=False)]
    return market.build(saved, used, policy_rate, whole.input_hash)


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    data = fetch()
    market.save(data)
    market.save_monthly(market.to_monthly(data, load_config()))
    print(f"Saved {market.FOLDER} (not committed) and {market.PUBLISHED} (commit this one)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
