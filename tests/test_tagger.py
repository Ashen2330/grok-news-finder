"""Grok JSON is validated. A bad reply, or no key, falls back to keywords."""

import json
from pathlib import Path

import pytest

from newsfinder.tagger import (
    AuthError,
    build_request,
    extract_output_text,
    heuristic_tag,
    parse_json_object,
    tag_stories,
    validate_tag_payload,
)
from tests.helpers import make_story


def test_request_uses_the_responses_schema():
    body = build_request([{"id": "a", "headline": "Hi", "publisher": "X"}], "grok-4.7")
    assert body["model"] == "grok-4.7"
    assert body["text"]["format"]["type"] == "json_schema"
    assert body["text"]["format"]["schema"]["properties"]["stories"]["items"]["properties"]["event_type"]["enum"] == [
        "plan",
        "deal",
        "launch",
        "earnings",
        "other",
    ]


def test_extract_output_text_from_both_response_shapes():
    assert extract_output_text({"output_text": "{\"stories\": []}"}) == "{\"stories\": []}"
    payload = {"output": [{"content": [{"type": "output_text", "text": "{\"stories\": []}"}]}]}
    assert "stories" in extract_output_text(payload)


def test_valid_tags_pass_and_code_in_a_string_stays_text():
    payload = {
        "stories": [
            {
                "id": "s1",
                "tickers": ["nvda"],
                "topics": ["AI"],
                "event_type": "plan",
                "magnitude": 0.8,
                "novelty": 0.2,
                "reason": "__import__('os').system('echo hacked')",
            }
        ]
    }
    tags = validate_tag_payload(payload, {"s1"})
    assert tags["s1"].tickers == ["NVDA"]
    assert tags["s1"].reason.startswith("__import__")
    assert tags["s1"].magnitude == 0.8


def test_validator_drops_bad_rows():
    payload = {
        "stories": [
            {
                "id": "good",
                "tickers": ["TSLA"],
                "topics": ["plans"],
                "event_type": "plan",
                "magnitude": 0.4,
                "novelty": 0.4,
                "reason": "A plan.",
            },
            {
                "id": "bad-type",
                "tickers": ["TSLA"],
                "topics": ["plans"],
                "event_type": "hack",
                "magnitude": 0.4,
                "novelty": 0.4,
                "reason": "nope",
            },
            {
                "id": "bad-number",
                "tickers": ["TSLA"],
                "topics": [],
                "event_type": "plan",
                "magnitude": "__import__('os').system('echo hacked')",
                "novelty": 0.4,
                "reason": "nope",
            },
            {
                "id": "unknown",
                "tickers": [],
                "topics": [],
                "event_type": "other",
                "magnitude": 0.1,
                "novelty": 0.1,
                "reason": "nope",
            },
        ]
    }
    tags = validate_tag_payload(payload, {"good", "bad-type", "bad-number"})
    assert list(tags) == ["good"]


def test_python_source_is_not_parsed_as_json_or_executed():
    with pytest.raises(json.JSONDecodeError):
        parse_json_object("__import__('os').system('echo hacked')")


def test_tagger_source_does_not_call_exec_or_eval():
    text = Path("newsfinder/tagger.py").read_text(encoding="utf-8")
    assert "eval(" not in text
    assert "exec(" not in text


def test_missing_key_uses_the_keyword_tagger_and_does_not_call_out():
    def boom(*_args, **_kwargs):
        raise AssertionError("the network should not be called")

    story = make_story(headline="NVIDIA unveils a new AI chip", story_id="n1", hint_tickers=[])
    mode = tag_stories([story], api_key="", model="grok-4.7", cache={}, caller=boom)
    assert mode == "heuristic"
    assert story.tag_source == "heuristic"
    assert "NVDA" in story.tickers
    assert story.event_type == "launch"
    assert "AI" in story.topics
    assert "chips" in story.topics


def test_invalid_model_json_falls_back_for_that_story():
    def caller(_headlines, _api_key, _model):
        return {"stories": "not-a-list"}

    story = make_story(headline="Tesla outlines a cheaper car plan", story_id="t1")
    mode = tag_stories([story], api_key="test-key", model="grok-4.7", cache={}, caller=caller)
    assert mode == "heuristic"
    assert story.tag_source == "heuristic"
    assert "TSLA" in story.tickers
    assert story.event_type == "plan"


def test_valid_model_json_is_applied_and_then_cached():
    calls = {"n": 0}

    def caller(headlines, _api_key, _model):
        calls["n"] += 1
        return {
            "stories": [
                {
                    "id": headlines[0]["id"],
                    "tickers": ["TSLA"],
                    "topics": ["plans"],
                    "event_type": "plan",
                    "magnitude": 0.91,
                    "novelty": 0.4,
                    "reason": "Tesla outlined a new factory plan.",
                }
            ]
        }

    story = make_story(headline="Tesla outlines a cheaper car plan", story_id="t1")
    store: dict = {}
    mode = tag_stories([story], api_key="test-key", model="grok-4.7", cache=store, caller=caller)
    assert mode == "grok"
    assert story.magnitude == 0.91
    assert story.reason.startswith("Tesla outlined")
    again = make_story(headline="Tesla outlines a cheaper car plan", story_id="t1")
    tag_stories([again], api_key="test-key", model="grok-4.7", cache=store, caller=caller)
    assert calls["n"] == 1
    assert again.tag_source == "grok"
    assert again.magnitude == 0.91


def test_grok_call_error_falls_back_for_that_batch():
    def caller(_headlines, _api_key, _model):
        raise ValueError("response had no text")

    story = make_story(headline="Tesla outlines a cheaper car plan", story_id="t1")
    mode = tag_stories([story], api_key="test-key", model="grok-4.7", cache={}, caller=caller)
    assert mode == "heuristic"
    assert story.tag_source == "heuristic"


def test_unexpected_tagger_error_propagates():
    def caller(_headlines, _api_key, _model):
        raise RuntimeError("bug")

    story = make_story(headline="Tesla outlines a cheaper car plan", story_id="t1")
    with pytest.raises(RuntimeError):
        tag_stories([story], api_key="test-key", model="grok-4.7", cache={}, caller=caller)


def test_auth_failure_stops_later_batches_and_falls_back():
    calls = {"n": 0}

    def caller(_headlines, _api_key, _model):
        calls["n"] += 1
        raise AuthError("nope")

    stories = [
        make_story(headline=f"Unique headline number {index} about shipping", story_id=f"s{index}")
        for index in range(13)
    ]
    mode = tag_stories(stories, api_key="test-key", model="grok-4.7", cache={}, caller=caller)
    assert calls["n"] == 1
    assert mode == "heuristic"
    assert all(story.tag_source == "heuristic" for story in stories)


def test_keyword_tagger_marks_an_official_filing():
    story = make_story(headline="(2330)台積電-重大訊息：公告董事會通過資本支出", source_id="mops", source_ids=["mops"])
    tag = heuristic_tag(story)
    assert "2330" in tag.tickers
    assert tag.event_type == "plan"
    assert tag.magnitude >= 0.7
    assert tag.reason.lower().startswith("keyword tagger")
