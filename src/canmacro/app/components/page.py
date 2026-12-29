"""Parts every page shares. Pages read saved results and never contact a data source."""

import streamlit as st

from canmacro.app.components import display
from canmacro.config import Config, load_config
from canmacro.data import DataError
from canmacro.features import study
from canmacro.validation import assessment


@st.cache_data(ttl=3600)
def results() -> study.Study:
    return study.load()


@st.cache_data(ttl=3600)
def strategy_results() -> assessment.Assessment:
    return assessment.load()


@st.cache_resource
def settings() -> Config:
    return load_config()


def begin(title: str) -> None:
    st.set_page_config(page_title=title, layout="wide")
    st.title(title)
    st.warning(display.DISCLAIMER)


def saved_results() -> study.Study:
    """Show where the figures came from, or stop with an explanation if there are none."""
    try:
        found = results()
    except DataError as error:
        st.error(str(error))
        st.stop()
    meta = found.meta
    st.caption(
        f"Data as of {meta['data_as_of']} · computed {meta['computed']} · seed {meta['seed']} · "
        f"{meta['resamples']:,} bootstrap resamples · input hash {meta['input_hash']}"
    )
    st.info(f"{display.SAMPLE_NOTE} {display.LAG_NOTE}")
    return found


def end() -> None:
    st.divider()
    st.caption(display.DISCLAIMER)
