"""Shared fixtures. No test may touch the network (brief A7)."""

import socket
from typing import Any, NoReturn

import pytest

from canmacro.app.components import market
from canmacro.data import DataError


@pytest.fixture(autouse=True)
def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: Any, **kwargs: Any) -> NoReturn:
        raise RuntimeError("Tests must not use the network; use tests/fixtures/ instead.")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


@pytest.fixture(autouse=True)
def _no_background_prices(monkeypatch: pytest.MonkeyPatch) -> None:
    """The app loads prices on a worker thread, which could outlive the block above."""

    def refuse() -> NoReturn:
        raise DataError("Tests do not load prices.")

    monkeypatch.setattr(market, "load", refuse)
    market.job.clear()
