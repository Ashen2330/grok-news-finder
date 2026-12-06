"""The weekday digest: the same ranking, cut to the top stories.

An empty run becomes one quiet line. The script writes JSON. It does
not post, and it does not commit anything back to the repo.
"""

from __future__ import annotations

from datetime import datetime, timezone

from newsfinder.models import SourceStatus, Story

DIGEST_MAX = 8


def build_digest(
    ranked: list[Story],
    statuses: list[SourceStatus] | None = None,
    generated_at: datetime | None = None,
) -> dict:
    moment = generated_at or datetime.now(timezone.utc)
    chosen = list(ranked[:DIGEST_MAX])
    if not chosen:
        message = "Quiet day — no stories came in from the feeds."
        payload = {
            "status": "quiet",
            "message": message,
            "text": message,
            "generated_at": moment.isoformat(),
            "count": 0,
            "stories": [],
            "sources": [_status_dict(status) for status in statuses or []],
        }
        return payload
    stories = [_story_dict(story) for story in chosen]
    if len(ranked) >= 5:
        message = f"{len(stories)} stories for the digest."
    else:
        message = f"Only {len(stories)} stories loaded."
    return {
        "status": "ok",
        "message": message,
        "text": format_digest_text(stories),
        "generated_at": moment.isoformat(),
        "count": len(stories),
        "stories": stories,
        "sources": [_status_dict(status) for status in statuses or []],
    }


def format_digest_text(stories: list[dict]) -> str:
    lines = ["Grok News Finder — top stories"]
    for index, story in enumerate(stories, start=1):
        reason = story.get("reason") or "No one-line reason."
        lines.append(
            f"{index}. ({story['score']:.2f}) {story['headline']} — {reason} {story['link']}"
        )
    return "\n".join(lines)


def _story_dict(story: Story) -> dict:
    return {
        "headline": story.headline,
        "publisher": story.publisher,
        "link": story.link,
        "time": story.published.isoformat() if story.published else None,
        "snippet": story.snippet,
        "score": round(story.score, 4),
        "reason": story.reason,
        "tickers": list(story.tickers),
        "why": list(story.why),
        "source": story.source_id,
    }


def _status_dict(status: SourceStatus) -> dict:
    return {
        "source_id": status.source_id,
        "label": status.label,
        "ok": status.ok,
        "count": status.count,
        "error": status.error,
    }
