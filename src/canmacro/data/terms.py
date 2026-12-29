"""Refuse to collect from any source whose terms have not been reviewed (config/providers.yaml)."""

from functools import lru_cache

from canmacro.config import ProviderTerms, load_config
from canmacro.data import DataError


@lru_cache(maxsize=1)
def _providers() -> dict[str, ProviderTerms]:
    return load_config().providers.providers


def require(provider: str) -> None:
    """Raise unless automated collection from `provider` is allowed."""
    entry = _providers().get(provider)
    if entry is None:
        raise DataError(f"{provider} is not in config/providers.yaml. Review its terms first.")
    if entry.terms_reviewed is None:
        raise DataError(f"The terms of {entry.name} have not been reviewed: {entry.terms_url}")
    if entry.automated_access == "prohibited" and entry.owner_exception is None:
        raise DataError(f"{entry.name} does not allow automated collection: {entry.finding}")


def require_host(host: str) -> None:
    for name, entry in _providers().items():
        if host in entry.hosts:
            return require(name)
    raise DataError(f"No provider in config/providers.yaml covers {host}. Review its terms first.")
