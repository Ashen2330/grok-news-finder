"""The digest keeps the top stories, or one quiet line when the list is empty."""

from newsfinder.digest import build_digest
from tests.helpers import make_story


def test_empty_run_is_a_one_line_quiet_day():
    payload = build_digest([])
    assert payload["status"] == "quiet"
    assert payload["count"] == 0
    assert payload["stories"] == []
    assert payload["text"] == payload["message"]
    assert "\n" not in payload["text"]
    assert "Quiet day" in payload["text"]


def test_digest_keeps_at_most_eight_in_rank_order():
    stories = []
    for index in range(10):
        story = make_story(
            story_id=str(index),
            headline=f"Story {index} headline",
            link=f"https://example.com/{index}",
        )
        story.score = 1 - index / 100
        story.why = ["Magnitude"]
        stories.append(story)
    payload = build_digest(stories)
    assert payload["status"] == "ok"
    assert payload["count"] == 8
    assert payload["stories"][0]["headline"] == "Story 0 headline"
    assert payload["stories"][-1]["headline"] == "Story 7 headline"
    assert "Story 0 headline" in payload["text"]
    assert "Story 9 headline" not in payload["text"]
    assert "xai-" not in payload["text"]


def test_short_list_is_not_called_quiet():
    stories = [make_story(headline=f"Only {index}", story_id=str(index)) for index in range(3)]
    for story in stories:
        story.score = 0.2
    payload = build_digest(stories)
    assert payload["status"] == "ok"
    assert payload["count"] == 3
    assert "Only 3" in payload["message"]
