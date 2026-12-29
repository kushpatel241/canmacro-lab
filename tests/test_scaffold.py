import importlib
import pkgutil
import socket

import pytest

import canmacro
from canmacro.config import ROOT


def test_every_module_imports() -> None:
    names = [m.name for m in pkgutil.walk_packages(canmacro.__path__, "canmacro.")]
    assert "canmacro.validation.registry" in names
    for name in names:
        importlib.import_module(name)


def test_env_example_has_no_values() -> None:
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assignments = [x for x in lines if x and not x.startswith("#")]
    assert "EIA_API_KEY=" in assignments
    assert all(x.endswith("=") for x in assignments)


def test_network_is_blocked() -> None:
    with pytest.raises(RuntimeError, match="must not use the network"):
        socket.create_connection(("example.com", 443))
