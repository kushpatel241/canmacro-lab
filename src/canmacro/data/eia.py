"""US Energy Information Administration API v2 client. Needs a free `EIA_API_KEY`."""

import json
from typing import Any

import pandas as pd

from canmacro.config import require_secret
from canmacro.data import DataError, Description, http

URL = "https://api.eia.gov/v2/petroleum/pri/spt/data/"
PAGE_SIZE = 5000  # the API's maximum


def _page(series_id: str, offset: int, length: int) -> list[dict[str, Any]]:
    content = http.fetch(
        URL,
        params={
            "frequency": "daily",
            "data[0]": "value",
            "facets[series][]": series_id,
            "sort[0][column]": "period",
            "sort[0][direction]": "asc",
            "offset": str(offset),
            "length": str(length),
        },
        secret_params={"api_key": require_secret("EIA_API_KEY")},
    )
    rows: list[dict[str, Any]] = json.loads(content)["response"]["data"]
    return rows


def describe(series_id: str) -> Description:
    rows = _page(series_id, 0, 1)
    if not rows:
        raise DataError(f"EIA has no series {series_id}")
    return Description(rows[0]["series-description"], rows[0]["units"], "daily")


def observations(series_id: str) -> pd.Series:
    rows: list[dict[str, Any]] = []
    while True:
        page = _page(series_id, len(rows), PAGE_SIZE)
        rows += page
        if len(page) < PAGE_SIZE:
            break
    if not rows or {r["series"] for r in rows} != {series_id}:
        raise DataError(f"EIA returned no data, or the wrong series, for {series_id}")
    values = {r["period"]: float(r["value"]) for r in rows if r["value"] is not None}
    series = pd.Series(values, dtype=float)
    series.index = pd.DatetimeIndex(pd.to_datetime(series.index))
    return series.sort_index()
