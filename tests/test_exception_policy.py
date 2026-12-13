"""The fail-soft policy lives in isolate(), and ruff keeps it there."""

import re
import subprocess
import sys
from pathlib import Path

from newsfinder.isolate import isolate
from newsfinder.models import SourceStatus
from newsfinder.pipeline import build_corpus
from newsfinder.prefs import default_prefs, prefs_from_query
from tests.helpers import make_story

ROOT = Path(__file__).resolve().parents[1]
NEWSFINDER = ROOT / "newsfinder"
FIXTURE = ROOT / "tests" / "fixtures" / "broad_except.py"

_BROAD_EXCEPT = re.compile(r"except\s+Exception\b")
_BARE_EXCEPT = re.compile(r"except\s*:")


def test_isolate_returns_the_call_result():
    assert isolate("ok", lambda: 3, 0) == 3


def test_isolate_returns_fallback_and_names_the_step():
    seen = []

    def boom():
        raise RuntimeError("nope")

    def note(step, exc):
        seen.append((step, type(exc), str(exc)))

    assert isolate("fetch_all", boom, [], on_error=note) == []
    assert seen == [("fetch_all", RuntimeError, "nope")]


def test_isolate_skips_on_error_when_the_call_succeeds():
    def note(_step, _exc):
        raise AssertionError("on_error should not run")

    assert isolate("ok", lambda: "value", "fallback", on_error=note) == "value"


def test_query_params_without_a_mapping_stay_on_defaults():
    assert prefs_from_query(None).topics == default_prefs().topics


def test_fetch_failure_becomes_one_status_row(monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("feeds down")

    monkeypatch.setattr(
        "newsfinder.pipeline.load_settings",
        lambda: {
            "api_key": "",
            "model": "grok-4.7",
            "sec_contact_email": "student@example.com",
        },
    )
    monkeypatch.setattr("newsfinder.pipeline.fetch_all", boom)
    monkeypatch.setattr("newsfinder.pipeline.download_prices", lambda *_args, **_kwargs: {})
    monkeypatch.setattr("newsfinder.tagger._save_cache", lambda *_args, **_kwargs: None)
    corpus = build_corpus(default_prefs())
    assert corpus["stories"] == []
    assert corpus["statuses"] == [
        {
            "source_id": "feeds",
            "label": "Feeds",
            "ok": False,
            "count": 0,
            "error": "feeds down",
        }
    ]
    assert corpus["tagger"] == "heuristic"
    assert corpus["prices"] == {}


def test_dedup_failure_keeps_the_fetched_stories(monkeypatch):
    story = make_story(headline="NVIDIA unveils a new AI chip")
    status = SourceStatus("cnyes_headline", "鉅亨 頭條", True, 1, "")

    def broken_dedup(*_args, **_kwargs):
        raise RuntimeError("dedup")

    monkeypatch.setattr(
        "newsfinder.pipeline.load_settings",
        lambda: {
            "api_key": "",
            "model": "grok-4.7",
            "sec_contact_email": "student@example.com",
        },
    )
    monkeypatch.setattr("newsfinder.pipeline.fetch_all", lambda *_args, **_kwargs: ([story], [status]))
    monkeypatch.setattr("newsfinder.pipeline.deduplicate", broken_dedup)
    monkeypatch.setattr("newsfinder.pipeline.download_prices", lambda *_args, **_kwargs: {})
    monkeypatch.setattr("newsfinder.tagger._save_cache", lambda *_args, **_kwargs: None)
    corpus = build_corpus(default_prefs())
    assert [item["headline"] for item in corpus["stories"]] == ["NVIDIA unveils a new AI chip"]
    assert corpus["statuses"][0]["ok"] is True


def test_newsfinder_has_no_broad_except_outside_isolate():
    offenders: list[str] = []
    for path in sorted(NEWSFINDER.rglob("*.py")):
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8")
        if "# noqa: BLE001" in text:
            offenders.append(f"{rel} has # noqa: BLE001")
        if rel == "newsfinder/isolate.py":
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            code = line.split("#", 1)[0]
            if _BROAD_EXCEPT.search(code) or _BARE_EXCEPT.search(code):
                offenders.append(f"{rel}:{lineno}: {line.strip()}")
    assert offenders == []


def test_ruff_reports_ble001_on_the_pre_fix_fixture():
    """The lint CI runs must still catch a raw except and one hidden by noqa."""

    text = FIXTURE.read_text(encoding="utf-8")
    assert "except Exception:" in text
    assert "# noqa: BLE001" in text

    ignored = _ruff(["check", "--ignore-noqa", str(FIXTURE)])
    assert ignored.returncode != 0
    output = ignored.stdout + ignored.stderr
    assert output.count("BLE001") >= 2

    respected = _ruff(["check", str(FIXTURE)])
    assert respected.returncode != 0
    assert "BLE001" in respected.stdout + respected.stderr


def _ruff(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "ruff", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
