"""US Treasury daily par yield curve client. IDs look like `10 Yr - 2 Yr`."""

import io

import pandas as pd

from canmacro.data import DataError, Description, http

URL = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/all/all"
)
PARAMS = {
    "type": "daily_treasury_yield_curve",
    "field_tdr_date_value": "all",
    "_format": "csv",
}


def describe(series_id: str) -> Description:
    """The Treasury has no metadata endpoint, so this restates its column headings."""
    return Description(f"Daily Treasury par yield curve, {series_id}", "Percent", "Business daily")


def parse(content: bytes, series_id: str) -> pd.Series:
    long, short = series_id.split(" - ")
    frame = pd.read_csv(io.BytesIO(content))
    if missing := {"Date", long, short} - set(frame.columns):
        raise DataError(f"Treasury file is missing columns: {sorted(missing)}")
    index = pd.DatetimeIndex(pd.to_datetime(frame["Date"], format="%m/%d/%Y"))
    if index.has_duplicates:
        raise DataError("Treasury file has duplicate dates")
    spread = (frame[long] - frame[short]).set_axis(index).dropna().sort_index()
    if spread.empty:
        raise DataError("Treasury file has no observations")
    return spread.round(2)


def observations(series_id: str) -> pd.Series:
    return parse(http.fetch(URL, params=PARAMS), series_id)
