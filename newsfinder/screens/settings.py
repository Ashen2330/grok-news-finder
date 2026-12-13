"""Settings page: what the sliders mean, plus JSON download and upload."""

import streamlit as st

from newsfinder.isolate import isolate
from newsfinder.prefs import default_prefs
from newsfinder.ui import current_prefs, queue_setup, read_setup_upload, setup_json


def _reset() -> None:
    queue_setup(default_prefs())


def page() -> None:
    prefs = current_prefs()

    st.title("Settings")
    st.write(
        "The controls live in the sidebar so they stay put on Feed, Story, and About. "
        "This page saves that setup to a JSON file and loads one back. There is no account."
    )
    st.write(
        "Magnitude cannot be turned off. Its slider stops at 0.15 so a huge surprise "
        "can still climb even when it sits outside your topics."
    )

    st.subheader("Current setup")
    st.json(prefs.to_dict())
    st.download_button(
        "Download setup JSON",
        data=setup_json(prefs),
        file_name="grok-news-finder-setup.json",
        mime="application/json",
    )

    uploaded = st.file_uploader("Load a JSON setup", type=["json"])
    if uploaded is not None:
        token = f"{uploaded.name}:{uploaded.size}"
        if token != st.session_state.get("_loaded_token"):
            errors: list[Exception] = []

            def _failed(_step: str, exc: Exception) -> None:
                errors.append(exc)

            loaded = isolate(
                "setup upload",
                lambda: read_setup_upload(uploaded.getvalue()),
                None,
                on_error=_failed,
            )
            if errors:
                st.error(f"Could not read that file: {errors[0]}")
            else:
                st.session_state._loaded_token = token
                queue_setup(loaded)
                st.rerun()

    st.button("Reset to defaults", on_click=_reset)

    st.subheader("What each weight does")
    st.markdown(
        """
| Weight | Default | What moves it |
| --- | --- | --- |
| Magnitude | 0.30, floor 0.15 | How big the event looks, plus a bump for an SEC 8-K or a MOPS filing. |
| Watchlist | 0.25 | Direct ticker match scores 1. A top holding of 0050 or 0052, such as 2330, scores 0.70. |
| Topics | 0.20 | Share of your topics the story touches. Zero overlap adds zero points and keeps the row. |
| Reaction | 0.15 | Absolute 1-day abnormal return versus SPY or 0050.TW, and volume versus a 20-day average. |
| Novelty | 0.10 | Higher for a headline seen on one feed. Lower when many feeds repeat it, or it is days old. |
"""
    )
    st.caption("Defaults add up to 1. If you raise the sliders, the score can rise above 1. Rank uses the sum either way.")
