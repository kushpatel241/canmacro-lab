"""Trials run in this browser session.

The app never writes to the committed registry, because its host discards files on restart. It keeps
this separate record instead, which lasts only as long as the session.
"""

import json

import pandas as pd
import streamlit as st

from canmacro.backtest.strategy import Strategy
from canmacro.validation import registry

KEY = "session_trials"
SPREAD = "session_spread"
TRIED = "session_strategies"


def note_trial(trial: registry.Trial) -> None:
    """Call this for every configuration a visitor evaluates. Repeats do not count twice."""
    if trial.config_hash not in set(registry.read()["config_hash"]):
        seen: dict[str, dict[str, object]] = st.session_state.setdefault(KEY, {})
        seen[trial.config_hash] = {
            "panel": trial.parameters.get("panel"),
            "cash": trial.full_sample_sharpe,
            "benchmark": trial.full_sample_active_sharpe,
        }


def count() -> int:
    return len(st.session_state.get(KEY, {}))


def spread(panel: str, against: registry.Against) -> float:
    """Standard deviation of Sharpe ratios across all registered trials and this session's.

    It never falls below the registered trials' own, nor below its own earlier level, so that
    testing more strategies can only raise the bar.
    """
    registered = registry.everything().sharpes(panel, against)
    mine = [t[against] for t in st.session_state.get(KEY, {}).values() if t["panel"] == panel]
    pooled = pd.concat([registered, pd.Series(mine, dtype=float)])
    highest: dict[str, float] = st.session_state.setdefault(SPREAD, {})
    key = f"{panel} {against}"
    highest[key] = max(
        float(registered.std(ddof=1)), float(pooled.std(ddof=1)), highest.get(key, 0.0)
    )
    return highest[key]


def note_strategy(strategy: Strategy) -> None:
    tried: list[str] = st.session_state.setdefault(TRIED, [])
    text = strategy.model_dump_json()
    if text not in tried:
        tried.append(text)


def export() -> str:
    """Every strategy tried in this session, for scripts/register_strategies.py."""
    return json.dumps([json.loads(t) for t in st.session_state.get(TRIED, [])], indent=2) + "\n"
