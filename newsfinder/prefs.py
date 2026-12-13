"""What each visitor controls.

There are no accounts. A setup is topics, a watchlist, and five weights.
The same setup can live in the sidebar, the URL, or a JSON file.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

MAGNITUDE_FLOOR = 0.15

DEFAULT_TOPICS = [
    "big company plans",
    "deals",
    "launches",
    "AI",
    "chips",
]
DEFAULT_WATCHLIST = ["0050", "0052"]


@dataclass(frozen=True)
class Weights:
    magnitude: float = 0.30
    watchlist: float = 0.25
    topics: float = 0.20
    reaction: float = 0.15
    novelty: float = 0.10

    def clamped(self) -> "Weights":
        """Keep every slider in range. Magnitude cannot fall below the floor."""

        return Weights(
            magnitude=_clamp(self.magnitude, MAGNITUDE_FLOOR, 1.0),
            watchlist=_clamp(self.watchlist, 0.0, 1.0),
            topics=_clamp(self.topics, 0.0, 1.0),
            reaction=_clamp(self.reaction, 0.0, 1.0),
            novelty=_clamp(self.novelty, 0.0, 1.0),
        )


@dataclass(frozen=True)
class UserPrefs:
    topics: list[str]
    watchlist: list[str]
    weights: Weights

    def to_dict(self) -> dict:
        weights = self.weights.clamped()
        return {
            "topics": list(self.topics),
            "watchlist": list(self.watchlist),
            "weights": {
                "magnitude": weights.magnitude,
                "watchlist": weights.watchlist,
                "topics": weights.topics,
                "reaction": weights.reaction,
                "novelty": weights.novelty,
            },
        }


def default_prefs() -> UserPrefs:
    return UserPrefs(
        topics=list(DEFAULT_TOPICS),
        watchlist=list(DEFAULT_WATCHLIST),
        weights=Weights(),
    )


def parse_list(value: str) -> list[str]:
    parts = re.split(r"[,，\n]", value or "")
    items: list[str] = []
    for part in parts:
        item = part.strip()
        if item and item not in items:
            items.append(item)
    return items


def prefs_from_dict(data: dict) -> UserPrefs:
    if not isinstance(data, dict):
        raise ValueError("setup file must be a JSON object")
    topics = _as_list(data.get("topics"), DEFAULT_TOPICS)
    watchlist = _as_list(data.get("watchlist"), DEFAULT_WATCHLIST)
    raw_weights = data.get("weights") or {}
    if not isinstance(raw_weights, dict):
        raise ValueError("weights must be an object")
    base = default_prefs().weights
    weights = Weights(
        magnitude=_float_or(raw_weights.get("magnitude"), base.magnitude),
        watchlist=_float_or(raw_weights.get("watchlist"), base.watchlist),
        topics=_float_or(raw_weights.get("topics"), base.topics),
        reaction=_float_or(raw_weights.get("reaction"), base.reaction),
        novelty=_float_or(raw_weights.get("novelty"), base.novelty),
    ).clamped()
    return UserPrefs(topics=topics, watchlist=watchlist, weights=weights)


def prefs_from_json(text: str) -> UserPrefs:
    data = json.loads(text)
    return prefs_from_dict(data)


def prefs_from_query(params) -> UserPrefs:
    """Read a shared URL. Missing keys stay on the defaults."""

    base = default_prefs()
    topics = base.topics
    watchlist = base.watchlist
    if _present(params, "topics"):
        topics = parse_list(str(params.get("topics")))
    if _present(params, "watch"):
        watchlist = parse_list(str(params.get("watch")))
    weights = Weights(
        magnitude=_query_float(params, "w_mag", base.weights.magnitude),
        watchlist=_query_float(params, "w_watch", base.weights.watchlist),
        topics=_query_float(params, "w_topic", base.weights.topics),
        reaction=_query_float(params, "w_react", base.weights.reaction),
        novelty=_query_float(params, "w_novel", base.weights.novelty),
    ).clamped()
    return UserPrefs(topics=topics, watchlist=watchlist, weights=weights)


def _as_list(value, fallback: list[str]) -> list[str]:
    if value is None:
        return list(fallback)
    if isinstance(value, str):
        return parse_list(value)
    if isinstance(value, list):
        items = []
        for entry in value:
            text = str(entry).strip()
            if text and text not in items:
                items.append(text)
        return items
    raise ValueError("topics and watchlist must be lists of strings")


def _float_or(value, fallback: float) -> float:
    try:
        if isinstance(value, bool) or value is None:
            return fallback
        return float(value)
    except (TypeError, ValueError):
        return fallback


def _present(params, key: str) -> bool:
    try:
        return key in params and params.get(key) not in (None, "")
    except (TypeError, AttributeError):
        return False


def _query_float(params, key: str, fallback: float) -> float:
    if not _present(params, key):
        return fallback
    return _float_or(params.get(key), fallback)


def _clamp(value: float, low: float, high: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = low
    if number < low:
        return low
    if number > high:
        return high
    return number
