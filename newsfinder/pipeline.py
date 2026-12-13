"""Fetch, dedupe, tag, and price. The pages and the digest both start here."""

from __future__ import annotations

import hashlib

from newsfinder.dedup import deduplicate
from newsfinder.event_study import attach_studies
from newsfinder.isolate import isolate
from newsfinder.models import SourceStatus, Story, story_from_dict, story_to_dict
from newsfinder.prefs import UserPrefs
from newsfinder.prices import bars_from_payload, bars_to_payload, download_prices, tickers_for_prices
from newsfinder.settings import load_settings
from newsfinder.sources import fetch_all
from newsfinder.tagger import heuristic_tag, tag_stories
from newsfinder.textutil import title_key


def build_corpus(prefs: UserPrefs) -> dict:
    settings = load_settings()
    stories, statuses = _fetch_stories(prefs, settings["sec_contact_email"])
    stories = isolate("deduplicate", lambda: deduplicate(stories), list(stories))
    assign_ids(stories)
    mode = _tag_stories(stories, settings)
    prices = isolate(
        "download_prices",
        lambda: download_prices(tickers_for_prices(stories, prefs.watchlist)),
        {},
    )
    return {
        "stories": [story_to_dict(story) for story in stories],
        "prices": bars_to_payload(prices),
        "statuses": [
            {
                "source_id": status.source_id,
                "label": status.label,
                "ok": status.ok,
                "count": status.count,
                "error": status.error,
            }
            for status in statuses
        ],
        "tagger": mode,
        "model": settings["model"],
    }


def _fetch_stories(
    prefs: UserPrefs,
    contact_email: str,
) -> tuple[list[Story], list[SourceStatus]]:
    errors: list[Exception] = []

    def _failed(_step: str, exc: Exception) -> None:
        errors.append(exc)

    fetched = isolate(
        "fetch_all",
        lambda: fetch_all(prefs, contact_email),
        ([], []),
        on_error=_failed,
    )
    if errors:
        return [], [SourceStatus("feeds", "Feeds", False, 0, str(errors[0])[:180])]
    return fetched


def _tag_stories(stories: list[Story], settings: dict) -> str:
    def _failed(_step: str, _exc: Exception) -> None:
        for story in stories:
            _force_heuristic(story)

    return isolate(
        "tag_stories",
        lambda: tag_stories(
            stories,
            api_key=settings["api_key"],
            model=settings["model"],
        ),
        "heuristic",
        on_error=_failed,
    )


def present(corpus: dict, prefs: UserPrefs, now=None) -> list[Story]:
    """Rebuild stories, attach the event study, and rank with this visitor's weights."""

    from newsfinder.scoring import rank_stories

    stories = [story_from_dict(item) for item in corpus.get("stories") or []]
    prices = bars_from_payload(corpus.get("prices"))
    attach_studies(stories, prices, prefs.watchlist)
    return rank_stories(stories, prefs, now=now)


def statuses_from_corpus(corpus: dict) -> list[SourceStatus]:
    rows = []
    for item in corpus.get("statuses") or []:
        rows.append(
            SourceStatus(
                source_id=str(item.get("source_id") or ""),
                label=str(item.get("label") or ""),
                ok=bool(item.get("ok")),
                count=int(item.get("count") or 0),
                error=str(item.get("error") or ""),
            )
        )
    return rows


def assign_ids(stories: list[Story]) -> None:
    seen: set[str] = set()
    for story in stories:
        base = hashlib.sha256(title_key(story.headline).encode("utf-8")).hexdigest()[:16]
        story_id = base
        suffix = 2
        while story_id in seen:
            story_id = f"{base}-{suffix}"
            suffix += 1
        seen.add(story_id)
        story.story_id = story_id


def _force_heuristic(story: Story) -> None:
    from newsfinder.tagger import _apply

    _apply(story, heuristic_tag(story), "heuristic")
