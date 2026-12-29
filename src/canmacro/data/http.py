"""HTTP with exponential backoff, jitter and a per-host request budget."""

import logging
import random
import time
from collections import Counter
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urlparse

import requests

from canmacro.data import DataError, terms

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
MAX_REQUESTS_PER_HOST = 60
TIMEOUT_SECONDS = 60
_requests_made: Counter[str] = Counter()


class Transient(Exception):
    """A failure worth retrying."""


def retry[T](action: Callable[[], T], what: str) -> T:
    """Run `action`, retrying on Transient; raise DataError once every attempt has failed."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return action()
        except Transient as error:
            log.warning("%s failed attempt=%s error=%s", what, attempt, error)
            if attempt < MAX_ATTEMPTS:
                time.sleep(2 ** (attempt - 1) + random.uniform(0, 1))
    raise DataError(f"{what} failed after {MAX_ATTEMPTS} attempts")


def fetch(
    url: str,
    *,
    params: Mapping[str, str] | None = None,
    secret_params: Mapping[str, str] | None = None,
    json: Any = None,
) -> bytes:
    """Return the exact response bytes. POSTs when `json` is given.

    `secret_params` are sent but never logged or placed in an error message. A host whose
    terms have not been reviewed is refused.
    """
    host = urlparse(url).netloc
    terms.require_host(host)
    query = {**(params or {}), **(secret_params or {})}

    def attempt() -> bytes:
        _requests_made[host] += 1
        if _requests_made[host] > MAX_REQUESTS_PER_HOST:
            raise DataError(f"Request budget for {host} is exhausted")
        try:
            response = requests.request(
                "GET" if json is None else "POST",
                url,
                params=query or None,
                json=json,
                timeout=TIMEOUT_SECONDS,
            )
        except (requests.ConnectionError, requests.Timeout) as error:
            # The original message contains the full URL, so keep only its type.
            raise Transient(type(error).__name__) from None
        log.info("%s status=%s bytes=%s", url, response.status_code, len(response.content))
        if response.status_code == 429 or response.status_code >= 500:
            raise Transient(f"HTTP {response.status_code}")
        if not response.ok:
            raise DataError(f"{url} returned HTTP {response.status_code}")
        return response.content

    return retry(attempt, url)
