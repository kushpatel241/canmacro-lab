"""Bank of Canada Valet API client."""

import json

import pandas as pd

from canmacro.data import DataError, Description, http

BASE = "https://www.bankofcanada.ca/valet"


def describe(series_id: str) -> Description:
    details = json.loads(http.fetch(f"{BASE}/series/{series_id}/json"))["seriesDetails"]
    meta = details["metadata"]
    label = f"{details['label']}: {details['description']}"
    return Description(label, meta["unit"], meta["frequency"])


def parse(content: bytes, series_id: str) -> pd.Series:
    rows = json.loads(content)["observations"]
    values = {r["d"]: float(r[series_id]["v"]) for r in rows if r.get(series_id, {}).get("v")}
    if not values:
        raise DataError(f"Bank of Canada returned no observations for {series_id}")
    series = pd.Series(values, dtype=float)
    series.index = pd.DatetimeIndex(pd.to_datetime(series.index))
    return series.sort_index()


def observations(series_id: str) -> pd.Series:
    return parse(http.fetch(f"{BASE}/observations/{series_id}/json"), series_id)
