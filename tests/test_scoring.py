"""Score math: weights, the magnitude floor, holdings, and topics."""

from datetime import datetime, timezone

import pytest

from newsfinder.prefs import Weights, default_prefs, prefs_from_dict
from newsfinder.scoring import (
    breakdown,
    magnitude_component,
    rank_stories,
    reaction_component,
    total_score,
    watchlist_component,
)
from newsfinder.models import Components
from tests.helpers import make_story


NOW = datetime(2026, 12, 7, 16, 0, tzinfo=timezone.utc)


def test_default_weights_sum_and_floor():
    weights = Weights().clamped()
    assert weights.magnitude == 0.30
    assert weights.watchlist + weights.topics + weights.reaction + weights.novelty == pytest.approx(0.70)
    assert Weights(magnitude=0.0, watchlist=-1, topics=2).clamped().magnitude == 0.15
    assert Weights(magnitude=0.0, watchlist=-1, topics=2).clamped().watchlist == 0.0
    assert Weights(magnitude=0.0, watchlist=-1, topics=2).clamped().topics == 1.0


def test_json_setup_clamps_magnitude():
    prefs = prefs_from_dict(
        {
            "topics": ["AI"],
            "watchlist": ["NVDA"],
            "weights": {"magnitude": 0.01, "watchlist": 0.5, "topics": 0.5, "reaction": 0, "novelty": 0},
        }
    )
    assert prefs.weights.magnitude == 0.15
    assert prefs.topics == ["AI"]
    assert prefs.watchlist == ["NVDA"]


def test_total_score_is_the_weighted_sum():
    components = Components(1, 0.7, 0.5, 0.2, 0.4)
    weights = Weights()
    expected = 0.30 * 1 + 0.25 * 0.7 + 0.20 * 0.5 + 0.15 * 0.2 + 0.10 * 0.4
    assert total_score(components, weights) == pytest.approx(expected)
    points = sum(row["points"] for row in breakdown(components, weights))
    assert points == pytest.approx(expected)


def test_official_filing_boosts_magnitude():
    assert magnitude_component(0.2, is_official=True) == 0.55
    assert magnitude_component(0.9, is_official=True) == 1.0
    assert magnitude_component(0.9, is_official=False) == 0.9


def test_watchlist_direct_hit_beats_etf_holding():
    assert watchlist_component(["0050"], ["0050"]) == 1.0
    assert watchlist_component(["2330"], ["0050"]) == 0.70
    assert watchlist_component(["2330.TW"], ["0050"]) == 0.70
    assert watchlist_component(["NVDA"], ["0050", "0052"]) == 0.0
    assert watchlist_component(["NVDA"], ["nvda"]) == 1.0


def test_reaction_uses_absolute_move_and_volume():
    assert reaction_component(None, None) == 0.0
    assert reaction_component(0.03, None) == 1.0
    assert reaction_component(-0.03, None) == 1.0
    assert reaction_component(0.015, None) == pytest.approx(0.5)
    both = reaction_component(0.03, 3.0)
    assert both == 1.0
    quiet = reaction_component(0.0, 1.0)
    assert quiet == 0.0


def test_topic_miss_adds_no_topic_points_and_keeps_the_story():
    prefs = default_prefs()
    story = make_story(
        story_id="plain",
        headline="Port workers walk out on the coast",
        event_type="other",
        topics=[],
        magnitude=0.4,
    )
    ranked = rank_stories([story], prefs, now=NOW)
    assert len(ranked) == 1
    assert ranked[0].components.topics == 0.0
    assert ranked[0].score > 0


def test_rank_order_breaks_ties_by_headline():
    prefs = default_prefs()
    later = make_story(story_id="b", headline="Bravo factory note", magnitude=0.4, tickers=[])
    earlier = make_story(story_id="a", headline="Alpha factory note", magnitude=0.4, tickers=[])
    ranked = rank_stories([later, earlier], prefs, now=NOW)
    assert [story.story_id for story in ranked] == ["a", "b"]
    assert len(ranked) == 2
