"""Federal Reserve Board client for the GZ credit spread and excess bond premium (EBP)."""

import io
import logging
import re
from urllib.parse import urljoin, urlparse

import pandas as pd

from canmacro.data import DataError, Description, http

log = logging.getLogger(__name__)

# The CSV address is discovered from this page on every run rather than hardcoded.
NOTE_URL = (
    "https://www.federalreserve.gov/econres/notes/feds-notes/"
    "updating-the-recession-risk-and-the-excess-bond-premium-20161006.html"
)
LABELS = {
    "gz_spread": "Gilchrist-Zakrajsek corporate credit spread",
    "ebp": "Excess bond premium",
}


def find_csv_url(page_html: str, page_url: str = NOTE_URL) -> str:
    """Return the single EBP CSV link on the FEDS Note, refusing anything ambiguous."""
    hrefs = re.findall(r'href="([^"]*ebp[^"]*\.csv)"', page_html, flags=re.IGNORECASE)
    urls = {urljoin(page_url, href) for href in hrefs}
    if len(urls) != 1:
        raise DataError(f"Expected one EBP CSV link on {page_url}, found {sorted(urls)}")
    url = urls.pop()
    parts = urlparse(url)
    if parts.scheme != "https" or parts.hostname != "www.federalreserve.gov":
        raise DataError(f"EBP CSV link points outside the Federal Reserve Board: {url}")
    return url


def describe(series_id: str) -> Description:
    """The Board has no metadata endpoint; this restates the FEDS Note."""
    return Description(f"{LABELS[series_id]} (column {series_id})", "Percentage points", "Monthly")


def download(series_id: str) -> bytes:
    return http.fetch(find_csv_url(http.fetch(NOTE_URL).decode("utf-8")))


def parse(content: bytes, series_id: str) -> pd.Series:
    """Parse one column, refusing gaps and missing values."""
    frame = pd.read_csv(io.BytesIO(content))
    if missing := {"date", *LABELS} - set(frame.columns):
        raise DataError(f"EBP file is missing columns: {sorted(missing)}")
    # The June 2025 file really did end with a blank row.
    blank = frame.isna().all(axis=1)
    if blank.any():
        log.warning("EBP file: dropped %s fully blank row(s)", int(blank.sum()))
        frame = frame[~blank]
    if frame.empty or frame[["date", *LABELS]].isna().any(axis=None):
        raise DataError("EBP file is empty or has missing values")
    index = pd.DatetimeIndex(pd.to_datetime(frame["date"], format="mixed"))
    if not index.equals(pd.date_range(index[0], index[-1], freq="MS")):
        raise DataError("EBP dates are not consecutive months")
    return frame[series_id].astype(float).set_axis(index)
