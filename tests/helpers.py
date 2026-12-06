"""Shared story builder for the unit tests."""

from datetime import datetime, timezone

from newsfinder.models import Story


def make_story(**overrides) -> Story:
    payload = dict(
        headline="Example headline about a factory",
        publisher="Example",
        link="https://example.com/news/1",
        published=datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc),
        snippet="A short snippet.",
        source_id="cnyes_headline",
        source_ids=["cnyes_headline"],
        hint_tickers=[],
        tickers=[],
        topics=[],
        event_type="other",
        magnitude=0.3,
        model_novelty=0.5,
        reason="Test reason.",
        tag_source="heuristic",
        story_id="story",
    )
    payload.update(overrides)
    return Story(**payload)
