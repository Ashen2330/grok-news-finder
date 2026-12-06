"""An off-topic story with high Magnitude stays in the list and can rank first."""

from datetime import datetime, timezone

from newsfinder.prefs import Weights, default_prefs
from newsfinder.scoring import rank_stories
from tests.helpers import make_story

NOW = datetime(2026, 12, 7, 16, 0, tzinfo=timezone.utc)


def _story(**overrides):
    base = dict(
        published=NOW,
        model_novelty=0.5,
        source_ids=["cnyes_headline"],
        tickers=[],
        topics=[],
        event_type="other",
    )
    base.update(overrides)
    return make_story(**base)


def test_off_topic_high_magnitude_ranks_above_a_mild_on_topic_story():
    strong = _story(
        story_id="strong",
        headline="Supplier expands an AI chip plan",
        tickers=["2330"],
        topics=["AI", "chips"],
        event_type="plan",
        magnitude=1.0,
    )
    huge = _story(
        story_id="huge",
        headline="Port workers walk out on the coast",
        event_type="other",
        topics=[],
        magnitude=1.0,
    )
    mild = _story(
        story_id="mild",
        headline="A small product update",
        topics=["launches"],
        event_type="launch",
        magnitude=0.15,
    )
    ranked = rank_stories([mild, huge, strong], default_prefs(), now=NOW)
    assert [story.story_id for story in ranked] == ["strong", "huge", "mild"]
    assert len(ranked) == 3
    by_id = {story.story_id: story for story in ranked}
    assert by_id["huge"].components.topics == 0.0
    assert by_id["huge"].score > by_id["mild"].score
    assert "Magnitude" in by_id["huge"].why


def test_magnitude_floor_still_scores_an_off_topic_story():
    prefs = default_prefs()
    prefs = type(prefs)(
        topics=prefs.topics,
        watchlist=prefs.watchlist,
        weights=Weights(magnitude=0.0, watchlist=0, topics=0.2, reaction=0, novelty=0),
    )
    huge = _story(story_id="huge", headline="Port workers walk out on the coast", magnitude=1.0)
    mild = _story(
        story_id="mild",
        headline="A small product update",
        topics=["launches"],
        event_type="launch",
        magnitude=0.1,
    )
    ranked = rank_stories([mild, huge], prefs, now=NOW)
    assert {story.story_id for story in ranked} == {"huge", "mild"}
    assert ranked[0].story_id == "huge"
    assert prefs.weights.clamped().magnitude == 0.15
