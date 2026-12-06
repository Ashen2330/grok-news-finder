"""The shapes of the data that move through the app.

A story keeps the headline, publisher, link, time, and a short snippet.
Tags, scores, and the event study are computed later and can be rebuilt
from those fields plus daily prices.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass
class Bar:
    """One daily bar. ``session`` is the exchange date, not a timezone."""

    session: date
    close: float
    volume: float | None = None


@dataclass
class Horizon:
    """Simple return from the close before the event through ``days`` sessions."""

    days: int
    stock_return: float | None
    index_return: float | None
    abnormal_return: float | None


@dataclass
class EventStudy:
    """Price window for one story. Empty numbers mean the bars are not in yet."""

    ticker: str | None
    benchmark: str | None
    market: str | None
    event_date: date | None
    volume_ratio: float | None
    horizons: list[Horizon]
    note: str = ""

    def abnormal(self, days: int) -> float | None:
        for horizon in self.horizons:
            if horizon.days == days:
                return horizon.abnormal_return
        return None


@dataclass
class Components:
    """Each part is 0 to 1 before the user's weights are applied."""

    magnitude: float
    watchlist: float
    topics: float
    reaction: float
    novelty: float


@dataclass
class SourceStatus:
    source_id: str
    label: str
    ok: bool
    count: int
    error: str = ""


@dataclass
class Story:
    headline: str
    publisher: str
    link: str
    published: datetime | None
    snippet: str
    source_id: str
    source_ids: list[str] = field(default_factory=list)
    hint_tickers: list[str] = field(default_factory=list)
    tickers: list[str] = field(default_factory=list)
    topics: list[str] = field(default_factory=list)
    event_type: str = "other"
    magnitude: float = 0.3
    model_novelty: float | None = None
    reason: str = ""
    tag_source: str = ""
    story_id: str = ""
    study: EventStudy | None = None
    components: Components | None = None
    score: float = 0.0
    why: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.source_ids:
            self.source_ids = [self.source_id]

    @property
    def is_official(self) -> bool:
        return any(source in {"sec_8k", "mops"} for source in self.source_ids)


def story_to_dict(story: Story) -> dict:
    """Fields worth keeping after a fetch. Scores are computed again later."""

    return {
        "headline": story.headline,
        "publisher": story.publisher,
        "link": story.link,
        "published": story.published.isoformat() if story.published else None,
        "snippet": story.snippet,
        "source_id": story.source_id,
        "source_ids": list(story.source_ids),
        "tickers": list(story.tickers),
        "topics": list(story.topics),
        "event_type": story.event_type,
        "magnitude": story.magnitude,
        "model_novelty": story.model_novelty,
        "reason": story.reason,
        "tag_source": story.tag_source,
        "story_id": story.story_id,
    }


def story_from_dict(payload: dict) -> Story:
    published = payload.get("published")
    if isinstance(published, str) and published:
        published_at = datetime.fromisoformat(published)
    else:
        published_at = None
    return Story(
        headline=str(payload.get("headline") or ""),
        publisher=str(payload.get("publisher") or ""),
        link=str(payload.get("link") or ""),
        published=published_at,
        snippet=str(payload.get("snippet") or ""),
        source_id=str(payload.get("source_id") or ""),
        source_ids=list(payload.get("source_ids") or []),
        tickers=[str(ticker) for ticker in payload.get("tickers") or []],
        topics=[str(topic) for topic in payload.get("topics") or []],
        event_type=str(payload.get("event_type") or "other"),
        magnitude=float(payload.get("magnitude") or 0.0),
        model_novelty=payload.get("model_novelty"),
        reason=str(payload.get("reason") or ""),
        tag_source=str(payload.get("tag_source") or ""),
        story_id=str(payload.get("story_id") or ""),
    )
