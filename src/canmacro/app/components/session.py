"""Trials run in this browser session.

The app never writes to the committed registry, because its host discards files on restart. It keeps
this separate count instead, which lasts only as long as the session.
"""

import streamlit as st

from canmacro.validation import registry

KEY = "session_trials"


def note_trial(trial: registry.Trial) -> None:
    """Call this for every configuration a visitor evaluates. Repeats do not count twice."""
    if trial.config_hash not in set(registry.read()["config_hash"]):
        seen: set[str] = st.session_state.setdefault(KEY, set())
        seen.add(trial.config_hash)


def count() -> int:
    return len(st.session_state.get(KEY, set()))
