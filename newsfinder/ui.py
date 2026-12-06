"""Sidebar, cached fetch, and small display helpers.

The pages call this. The ranking math stays in scoring.py.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import streamlit as st

from newsfinder.models import Story
from newsfinder.pipeline import build_corpus, present, statuses_from_corpus
from newsfinder.prefs import (
    DEFAULT_TOPICS,
    DEFAULT_WATCHLIST,
    UserPrefs,
    Weights,
    default_prefs,
    parse_list,
    prefs_from_dict,
    prefs_from_json,
    prefs_from_query,
)

TAIPEI = ZoneInfo("Asia/Taipei")
CACHE_MINUTES = 45

CHIP_COLOR = {
    "Magnitude": "orange",
    "Watchlist": "blue",
    "Topics": "green",
    "Reaction": "red",
    "Novelty": "violet",
}

SOURCE_LABELS = {
    "google_business_us": "Google News",
    "google_business_tw": "Google News",
    "google_topic_us": "Google News",
    "google_topic_tw": "Google News",
    "yahoo_tw_market": "Yahoo股市",
    "yahoo_us_market": "Yahoo股市",
    "sec_8k": "SEC 8-K",
    "mops": "MOPS",
    "cnyes_headline": "鉅亨",
    "cnyes_tw_stock": "鉅亨",
    "cnyes_wd_stock": "鉅亨",
    "prnewswire": "PR Newswire",
}


_STORY_PAGE = None

# Bound to the URL and kept for the whole browser session, so a page change
# does not snap the sliders back to their minimums.
_WIDGET = {"bind": "query-params", "persist_state": "session"}


def register_story_page(page) -> None:
    global _STORY_PAGE
    _STORY_PAGE = page


def render_sidebar() -> UserPrefs:
    """Draw the sidebar once, from the app entrypoint, on every page."""

    pending = st.session_state.pop("pending_setup", None)
    if pending is not None:
        apply_setup(prefs_from_dict(pending))
    elif "w_mag" not in st.session_state:
        saved = st.session_state.get("setup")
        apply_setup(prefs_from_dict(saved) if isinstance(saved, dict) else prefs_from_query(st.query_params))

    st.sidebar.header("Your setup")
    st.sidebar.caption("These change the order only. Every loaded story stays in the ranking.")
    st.sidebar.slider(
        "Magnitude",
        min_value=0.15,
        max_value=1.0,
        value=0.30,
        step=0.05,
        key="w_mag",
        help="Always on. The slider stops at 0.15 so a big surprise can still rise.",
        **_WIDGET,
    )
    st.sidebar.slider(
        "Watchlist",
        min_value=0.0,
        max_value=1.0,
        value=0.25,
        step=0.05,
        key="w_watch",
        help="How much a ticker on your list, or a top holding of 0050 or 0052, should count.",
        **_WIDGET,
    )
    st.sidebar.slider(
        "Topics",
        min_value=0.0,
        max_value=1.0,
        value=0.20,
        step=0.05,
        key="w_topic",
        help="How much overlap with your topics should count. A miss lowers the score and leaves the story in the list.",
        **_WIDGET,
    )
    st.sidebar.slider(
        "Reaction",
        min_value=0.0,
        max_value=1.0,
        value=0.15,
        step=0.05,
        key="w_react",
        help="How much the event-session move versus the index, and volume versus the 20-day average, should count.",
        **_WIDGET,
    )
    st.sidebar.slider(
        "Novelty",
        min_value=0.0,
        max_value=1.0,
        value=0.10,
        step=0.05,
        key="w_novel",
        help="How much a first-seen headline should outrank a story copied across many feeds.",
        **_WIDGET,
    )
    st.sidebar.text_input(
        "Topics",
        value=", ".join(DEFAULT_TOPICS),
        key="topics",
        help="Comma-separated. Defaults cover big-company plans, deals, launches, AI, and chips.",
        **_WIDGET,
    )
    st.sidebar.text_input(
        "Watchlist",
        value=", ".join(DEFAULT_WATCHLIST),
        key="watch",
        help="Comma-separated tickers. 0050 and 0052 also boost their static top holdings, including 2330.",
        **_WIDGET,
    )
    prefs = current_prefs()
    st.session_state["setup"] = prefs.to_dict()
    return prefs


def current_prefs() -> UserPrefs:
    return prefs_from_state()


def load_ranked(prefs: UserPrefs):
    """Fetch (cached about 45 minutes) and rank with the current sliders."""

    corpus = cached_corpus(_topics_key(prefs), _watch_key(prefs))
    ranked = present(corpus, prefs)
    return corpus, ranked


def prefs_from_state() -> UserPrefs:
    return UserPrefs(
        topics=parse_list(str(st.session_state.get("topics", ""))),
        watchlist=parse_list(str(st.session_state.get("watch", ""))),
        weights=Weights(
            magnitude=float(st.session_state.w_mag),
            watchlist=float(st.session_state.w_watch),
            topics=float(st.session_state.w_topic),
            reaction=float(st.session_state.w_react),
            novelty=float(st.session_state.w_novel),
        ).clamped(),
    )


def apply_setup(prefs: UserPrefs) -> None:
    """Put a setup into the sidebar keys. Call this before the widgets are drawn."""

    weights = prefs.weights.clamped()
    st.session_state.topics = ", ".join(prefs.topics)
    st.session_state.watch = ", ".join(prefs.watchlist)
    st.session_state.w_mag = _snap(weights.magnitude, 0.15)
    st.session_state.w_watch = _snap(weights.watchlist, 0.0)
    st.session_state.w_topic = _snap(weights.topics, 0.0)
    st.session_state.w_react = _snap(weights.reaction, 0.0)
    st.session_state.w_novel = _snap(weights.novelty, 0.0)


def queue_setup(prefs: UserPrefs) -> None:
    """Ask the next run to apply a setup. Safe to call from a button."""

    st.session_state["pending_setup"] = prefs.to_dict()


def open_story(story_id: str) -> None:
    st.session_state["story_id"] = story_id
    if _STORY_PAGE is None:
        raise RuntimeError("Story page was not registered")
    st.switch_page(_STORY_PAGE, query_params={"story": story_id})


def format_time(stamp: datetime | None) -> str:
    if stamp is None:
        return "time unknown"
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(TAIPEI).strftime("%Y-%m-%d %H:%M Taipei")


def format_pct(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value * 100:+.2f}%"


def chips_markdown(names: list[str]) -> str:
    if not names:
        return ":gray[General]"
    return " ".join(f":{CHIP_COLOR.get(name, 'gray')}[{name}]" for name in names)


def source_label(story: Story) -> str:
    label = _one_source(story.source_id)
    extra = len(story.source_ids) - 1
    if extra > 0:
        return f"{label} +{extra}"
    return label


def tagger_caption(corpus: dict) -> str:
    mode = corpus.get("tagger")
    model = corpus.get("model") or "grok-4.7"
    if mode == "grok":
        return f"Tags this refresh: Grok ({model})."
    if mode == "mixed":
        return (
            f"Tags this refresh: Grok ({model}) for the newest headlines, "
            "and the keyword tagger for the rest."
        )
    return "Tags this refresh: keyword tagger. Add an XAI_API_KEY and Grok will take over the newest headlines."


def setup_json(prefs: UserPrefs) -> str:
    return json.dumps(prefs.to_dict(), indent=2, ensure_ascii=False)


def read_setup_upload(raw: bytes) -> UserPrefs:
    return prefs_from_json(raw.decode("utf-8"))


def corpus_statuses(corpus: dict):
    return statuses_from_corpus(corpus)


@st.cache_data(ttl=CACHE_MINUTES * 60, show_spinner="Loading feeds and tagging headlines…")
def cached_corpus(topics_key: str, watch_key: str) -> dict:
    prefs = UserPrefs(
        topics=[item for item in topics_key.split("\n") if item],
        watchlist=[item for item in watch_key.split("\n") if item],
        weights=Weights(),
    )
    return build_corpus(prefs)


def _topics_key(prefs: UserPrefs) -> str:
    return "\n".join(prefs.topics)


def _watch_key(prefs: UserPrefs) -> str:
    return "\n".join(prefs.watchlist)


def _snap(value: float, low: float) -> float:
    steps = round((float(value) - low) / 0.05)
    snapped = low + steps * 0.05
    return round(min(1.0, max(low, snapped)), 2)


def _one_source(source_id: str) -> str:
    if source_id.startswith("yahoo_finance"):
        return "Yahoo Finance"
    if source_id.startswith("google"):
        return "Google News"
    return SOURCE_LABELS.get(source_id, source_id)
