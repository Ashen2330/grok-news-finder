"""Collapse the same story when several feeds carry it.

Two items match when the URL matches (ignoring tracking parameters) or
when the titles are nearly the same. The survivor keeps the earliest
time, the longest snippet, and an official link when one of the copies
is an 8-K or a MOPS filing.
"""

from __future__ import annotations

from datetime import datetime
from urllib.parse import parse_qsl, urlencode, urlsplit

from newsfinder.models import Story
from newsfinder.textutil import title_key, title_tokens

from difflib import SequenceMatcher

_TRACKING = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "utm_id",
    "oc",
    "gclid",
    "fbclid",
    "tsrc",
    ".tsrc",
}


def deduplicate(stories: list[Story]) -> list[Story]:
    count = len(stories)
    if count < 2:
        return list(stories)
    parent = list(range(count))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left: int, right: int) -> None:
        root_left, root_right = find(left), find(right)
        if root_left != root_right:
            parent[root_right] = root_left

    by_url: dict[str, int] = {}
    keys: list[str] = []
    tokens: list[set[str]] = []
    for index, story in enumerate(stories):
        key = url_key(story.link)
        if key:
            if key in by_url:
                union(index, by_url[key])
            else:
                by_url[key] = index
        normalized = title_key(story.headline)
        keys.append(normalized)
        tokens.append(title_tokens(normalized))

    for left in range(count):
        if not keys[left]:
            continue
        for right in range(left + 1, count):
            if find(left) == find(right):
                continue
            if titles_similar(keys[left], keys[right], tokens[left], tokens[right]):
                union(left, right)

    groups: dict[int, list[Story]] = {}
    for index, story in enumerate(stories):
        groups.setdefault(find(index), []).append(story)
    merged = [merge_cluster(group) for group in groups.values()]
    merged.sort(key=lambda story: story.headline.lower())
    return merged


def url_key(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    parts = urlsplit(raw)
    if not parts.netloc:
        return raw.lower()
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key.lower() not in _TRACKING and not key.lower().startswith("utm_")
    ]
    host = parts.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = parts.path.rstrip("/") or "/"
    encoded = urlencode(query)
    base = f"{parts.scheme.lower()}://{host}{path}"
    return f"{base}?{encoded}" if encoded else base


def titles_similar(left: str, right: str, left_tokens: set[str], right_tokens: set[str]) -> bool:
    if left == right and len(left) >= 12:
        return True
    if left_tokens and right_tokens:
        overlap = len(left_tokens & right_tokens)
        union = len(left_tokens | right_tokens)
        if union and overlap >= 4 and overlap / union >= 0.72:
            return True
    if min(len(left), len(right)) >= 24:
        if SequenceMatcher(None, left, right).ratio() >= 0.9:
            return True
    return False


def merge_cluster(group: list[Story]) -> Story:
    primary = sorted(group, key=_preference)[0]
    published = _earliest(group)
    source_ids: list[str] = []
    hints: list[str] = []
    for story in group:
        if story.source_id not in source_ids:
            source_ids.append(story.source_id)
        for hint in story.hint_tickers:
            if hint not in hints:
                hints.append(hint)
    snippet = max((story.snippet or "" for story in group), key=len)
    return Story(
        headline=primary.headline,
        publisher=primary.publisher,
        link=primary.link,
        published=published,
        snippet=snippet,
        source_id=primary.source_id,
        source_ids=source_ids,
        hint_tickers=hints,
    )


def _preference(story: Story) -> tuple:
    official = 0 if story.source_id in {"sec_8k", "mops"} else 1
    if story.source_id in {"sec_8k", "mops"}:
        priority = 0
    elif story.source_id == "prnewswire":
        priority = 2
    elif story.source_id.startswith("cnyes"):
        priority = 3
    elif story.source_id.startswith("yahoo"):
        priority = 4
    else:
        priority = 5
    return (official, priority, -len(story.snippet or ""))


def _earliest(group: list[Story]) -> datetime | None:
    stamps = [story.published for story in group if story.published is not None]
    if not stamps:
        return None
    return min(stamps)
