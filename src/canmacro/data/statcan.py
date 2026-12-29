"""Statistics Canada Web Data Service client."""

import json
from typing import Any

import pandas as pd

from canmacro.data import DataError, Description, http

BASE = "https://www150.statcan.gc.ca/t1/wds/rest"


def _vector_number(series_id: str) -> int:
    return int(series_id.lstrip("vV"))


def _single(content: bytes) -> dict[str, Any]:
    replies = json.loads(content)
    if len(replies) != 1 or replies[0]["status"] != "SUCCESS":
        raise DataError(f"Statistics Canada request failed: {str(replies)[:200]}")
    result: dict[str, Any] = replies[0]["object"]
    return result


def describe(series_id: str) -> Description:
    vector = _vector_number(series_id)
    info = _single(http.fetch(f"{BASE}/getSeriesInfoFromVector", json=[{"vectorId": vector}]))
    codes = json.loads(http.fetch(f"{BASE}/getCodeSets"))["object"]
    units = {u["memberUomCode"]: u["memberUomEn"] for u in codes["uom"]}
    frequencies = {f["frequencyCode"]: f["frequencyDescEn"] for f in codes["frequency"]}
    return Description(
        f"{info['SeriesTitleEn']} (table {info['productId']})",
        units[info["memberUomCode"]],
        frequencies[info["frequencyCode"]],
    )


def download(series_id: str) -> bytes:
    """Return the full history of a vector as the exact bytes sent."""
    return http.fetch(
        f"{BASE}/getDataFromVectorByReferencePeriodRange",
        params={
            "vectorIds": f'"{_vector_number(series_id)}"',
            "startRefPeriod": "1900-01-01",
            "endReferencePeriod": "2100-01-01",
        },
    )


def parse(content: bytes, series_id: str) -> pd.Series:
    reply = _single(content)
    if reply["vectorId"] != _vector_number(series_id):
        raise DataError(f"Asked for {series_id}, received vector {reply['vectorId']}")
    points = {p["refPer"]: p["value"] for p in reply["vectorDataPoint"] if p["value"] is not None}
    if not points:
        raise DataError(f"Statistics Canada returned no observations for {series_id}")
    series = pd.Series(points, dtype=float)
    series.index = pd.DatetimeIndex(pd.to_datetime(series.index))
    return series.sort_index()


def observations(series_id: str) -> pd.Series:
    return parse(download(series_id), series_id)
