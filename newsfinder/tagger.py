"""Label each headline with tickers, a topic, and how big the event is.

Grok is asked for structured JSON through the xAI Responses API. The
reply is parsed with ``json.loads`` and checked against the schema.
It is never executed. If the key is missing or the call fails, a keyword
tagger fills in the same fields so the feed still ranks.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import requests

from newsfinder.market import normalize_ticker
from newsfinder.models import Story
from newsfinder.textutil import has_term, title_key

EVENT_TYPES = ("plan", "deal", "launch", "earnings", "other")
MAX_GROK_STORIES = 36
BATCH_SIZE = 12
API_URL = "https://api.x.ai/v1/responses"

TAG_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["stories"],
    "properties": {
        "stories": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "id",
                    "tickers",
                    "topics",
                    "event_type",
                    "magnitude",
                    "novelty",
                    "reason",
                ],
                "properties": {
                    "id": {"type": "string"},
                    "tickers": {"type": "array", "items": {"type": "string"}},
                    "topics": {"type": "array", "items": {"type": "string"}},
                    "event_type": {"type": "string", "enum": list(EVENT_TYPES)},
                    "magnitude": {"type": "number", "minimum": 0, "maximum": 1},
                    "novelty": {"type": "number", "minimum": 0, "maximum": 1},
                    "reason": {"type": "string"},
                },
            },
        }
    },
}

# Longer names first so "台積電" wins over a shorter fragment.
ALIASES: tuple[tuple[str, str], ...] = (
    ("台灣積體電路", "2330"),
    ("台積電", "2330"),
    ("tsmc", "2330"),
    ("鴻海", "2317"),
    ("hon hai", "2317"),
    ("聯發科", "2454"),
    ("mediatek", "2454"),
    ("日月光", "3711"),
    ("台達電", "2308"),
    ("聯電", "2303"),
    ("中信金", "2891"),
    ("富邦金", "2881"),
    ("國泰金", "2882"),
    ("廣達", "2382"),
    ("華碩", "2357"),
    ("緯穎", "6669"),
    ("緯創", "3231"),
    ("nvidia", "NVDA"),
    ("英偉達", "NVDA"),
    ("輝達", "NVDA"),
    ("tesla", "TSLA"),
    ("特斯拉", "TSLA"),
    ("broadcom", "AVGO"),
    ("博通", "AVGO"),
    ("apple", "AAPL"),
    ("蘋果", "AAPL"),
    ("microsoft", "MSFT"),
    ("微軟", "MSFT"),
    ("amazon", "AMZN"),
    ("google", "GOOGL"),
    ("alphabet", "GOOGL"),
    ("micron", "MU"),
    ("美光", "MU"),
    ("asml", "ASML"),
    ("qualcomm", "QCOM"),
    ("高通", "QCOM"),
)

US_SYMBOLS = (
    "NVDA",
    "TSLA",
    "AAPL",
    "MSFT",
    "AMZN",
    "GOOGL",
    "GOOG",
    "META",
    "AMD",
    "AVGO",
    "INTC",
    "TSM",
    "ASML",
    "MU",
    "QCOM",
    "AMAT",
    "LRCX",
    "ARM",
    "SMCI",
)

EVENT_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("earnings", ("earnings", "eps", "revenue", "profit", "財報", "營收", "獲利", "每股", "法說")),
    ("deal", ("merger", "acquisition", "acquire", "acquires", "buyout", "stake", "deal", "deals", "收購", "併購", "入股", "合併")),
    ("launch", ("launch", "launches", "unveil", "unveils", "debut", "推出", "發表", "亮相", "開賣")),
    ("plan", ("plan", "plans", "strategy", "capex", "expand", "expands", "factory", "invest", "invests", "計畫", "計劃", "規劃", "擴產", "資本支出")),
)

TOPIC_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("AI", ("ai", "artificial intelligence", "gpu", "llm", "generative", "人工智慧", "生成式")),
    ("chips", ("chip", "chips", "semiconductor", "foundry", "wafer", "memory", "半導體", "晶片", "晶圓", "記憶體")),
    ("plans", ("plan", "plans", "capex", "計畫", "計劃", "規劃", "擴產")),
    ("deals", ("deal", "deals", "merger", "acquisition", "收購", "併購")),
    ("launches", ("launch", "launches", "unveil", "unveils", "推出", "發表")),
    ("macro", ("fed", "inflation", "升息", "降息", "央行", "通膨")),
    ("regulation", ("antitrust", "probe", "調查", "裁罰", "法規")),
)

HIGH_IMPACT = (
    "bankrupt",
    "plunge",
    "surge",
    "record",
    "halt",
    "investigation",
    "billion",
    "意外",
    "暴跌",
    "暴漲",
    "創新高",
    "召回",
)


class AuthError(RuntimeError):
    """The API rejected the key. Stop calling it for this refresh."""


@dataclass
class Tag:
    tickers: list[str]
    topics: list[str]
    event_type: str
    magnitude: float
    novelty: float
    reason: str


def tag_stories(
    stories: list[Story],
    api_key: str,
    model: str,
    cache: dict | None = None,
    cache_path: Path | None = None,
    caller=None,
) -> str:
    """Tag in place. Returns ``grok``, ``heuristic``, or ``mixed``."""

    store = cache if cache is not None else _load_cache(cache_path)
    pending: list[Story] = []
    used_grok = False
    used_heuristic = False
    for story in stories:
        cached = store.get(_hash_story(story))
        if isinstance(cached, dict) and cached.get("tag_source") == "grok":
            saved = _tag_from_cache(cached)
            if saved is not None:
                _apply(story, saved, "grok")
                used_grok = True
                continue
        pending.append(story)

    pending.sort(key=lambda story: story.published or _EPOCH, reverse=True)
    grok_batch = pending[:MAX_GROK_STORIES] if api_key else []
    leftover = pending[len(grok_batch) :]
    for story in leftover:
        _apply(story, heuristic_tag(story), "heuristic")
        used_heuristic = True

    auth_failed = False
    call = caller or call_grok
    for batch in _chunks(grok_batch, BATCH_SIZE):
        if auth_failed:
            for story in batch:
                _apply(story, heuristic_tag(story), "heuristic")
                used_heuristic = True
            continue
        headlines = [
            {
                "id": story.story_id,
                "headline": story.headline,
                "publisher": story.publisher,
            }
            for story in batch
        ]
        try:
            payload = call(headlines, api_key, model)
            found = validate_tag_payload(payload, {story.story_id for story in batch})
        except AuthError:
            auth_failed = True
            found = {}
        except (requests.RequestException, json.JSONDecodeError, ValueError, AttributeError):
            # HTTP, JSON, and shape errors from call_grok. Not a blanket Exception.
            found = {}
        for story in batch:
            tag = found.get(story.story_id)
            if tag is None:
                _apply(story, heuristic_tag(story), "heuristic")
                used_heuristic = True
            else:
                _apply(story, tag, "grok")
                store[_hash_story(story)] = _tag_to_cache(tag)
                used_grok = True
    if cache is None:
        _save_cache(cache_path, store)
    elif cache_path is not None:
        _save_cache(cache_path, store)
    if used_grok and used_heuristic:
        return "mixed"
    if used_grok:
        return "grok"
    return "heuristic"


def build_request(headlines: list[dict], model: str) -> dict:
    instructions = (
        "You tag stock-market headlines for a ranking app. "
        "Return only JSON matching the schema. "
        "tickers are US symbols like NVDA or Taiwan codes like 2330, with no exchange suffix. "
        "event_type is plan, deal, launch, earnings, or other. "
        "magnitude is how large and surprising the event is, from 0 to 1. "
        "novelty is how new the information is, from 0 to 1. "
        "topics are short tags such as AI, chips, plans, deals, launches, macro, regulation. "
        "reason is one short sentence. Use the id from the input and do not add stories."
    )
    return {
        "model": model,
        "input": [
            {"role": "system", "content": instructions},
            {"role": "user", "content": json.dumps({"headlines": headlines}, ensure_ascii=False)},
        ],
        "text": {
            "format": {
                "type": "json_schema",
                "name": "story_tags",
                "strict": True,
                "schema": TAG_SCHEMA,
            }
        },
    }


def call_grok(headlines: list[dict], api_key: str, model: str, timeout: float = 45) -> dict:
    body = build_request(headlines, model)
    response = requests.post(
        API_URL,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json=body,
        timeout=timeout,
    )
    if response.status_code in {401, 403}:
        raise AuthError(f"xAI auth failed ({response.status_code})")
    response.raise_for_status()
    text = extract_output_text(response.json())
    return parse_json_object(text)


def extract_output_text(payload: dict) -> str:
    if isinstance(payload.get("output_text"), str):
        return payload["output_text"]
    chunks: list[str] = []
    for item in payload.get("output") or []:
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("text"), str) and item.get("type") in {None, "output_text", "message"}:
            chunks.append(item["text"])
        for content in item.get("content") or []:
            if isinstance(content, dict) and isinstance(content.get("text"), str):
                chunks.append(content["text"])
    if not chunks:
        raise ValueError("response had no text")
    return "\n".join(chunks)


def parse_json_object(text: str) -> dict:
    """Parse model text as JSON. This is the only way model output is read."""

    raw = text.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("top-level JSON must be an object")
    return value


def validate_tag_payload(payload: dict, expected_ids: set[str]) -> dict[str, Tag]:
    """Keep well-formed tags. Drop the rest. Never run the contents."""

    if not isinstance(payload, dict):
        return {}
    rows = payload.get("stories")
    if not isinstance(rows, list):
        return {}
    found: dict[str, Tag] = {}
    for row in rows:
        tag = _validate_row(row, expected_ids)
        if tag is not None:
            story_id, parsed = tag
            found[story_id] = parsed
    return found


def heuristic_tag(story: Story) -> Tag:
    text = f"{story.headline} {story.snippet}"
    event_type = "other"
    for name, words in EVENT_KEYWORDS:
        if any(has_term(text, word) for word in words):
            event_type = name
            break
    topics: list[str] = []
    for name, words in TOPIC_KEYWORDS:
        if any(has_term(text, word) for word in words) and name not in topics:
            topics.append(name)
    magnitude = 0.62 if story.is_official else 0.30
    if event_type != "other":
        magnitude += 0.12
    if any(has_term(text, word) for word in HIGH_IMPACT):
        magnitude += 0.22
    magnitude = max(0.0, min(1.0, magnitude))
    tickers = _guess_tickers(text, story.hint_tickers)
    return Tag(
        tickers=tickers,
        topics=topics[:6],
        event_type=event_type,
        magnitude=magnitude,
        novelty=0.65,
        reason=_heuristic_reason(event_type, topics, tickers, story.is_official),
    )


def _validate_row(row, expected_ids: set[str]) -> tuple[str, Tag] | None:
    if not isinstance(row, dict):
        return None
    story_id = row.get("id")
    if not isinstance(story_id, str) or story_id not in expected_ids:
        return None
    event_type = row.get("event_type")
    if event_type not in EVENT_TYPES:
        return None
    magnitude = _unit_float(row.get("magnitude"))
    novelty = _unit_float(row.get("novelty"))
    if magnitude is None or novelty is None:
        return None
    tickers = _string_list(row.get("tickers"), limit=6, item_limit=12)
    topics = _string_list(row.get("topics"), limit=6, item_limit=40)
    reason = row.get("reason")
    if tickers is None or topics is None or not isinstance(reason, str):
        return None
    reason = re.sub(r"\s+", " ", reason).strip()[:240]
    if not reason:
        reason = "Tagged from the headline."
    clean_tickers = []
    for ticker in tickers:
        normalized = normalize_ticker(ticker)
        if normalized and normalized not in clean_tickers:
            clean_tickers.append(normalized)
    return story_id, Tag(
        tickers=clean_tickers,
        topics=topics,
        event_type=event_type,
        magnitude=magnitude,
        novelty=novelty,
        reason=reason,
    )


def _unit_float(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if number != number or number < 0 or number > 1:
        return None
    return number


def _string_list(value, limit: int, item_limit: int) -> list[str] | None:
    if not isinstance(value, list):
        return None
    items: list[str] = []
    for entry in value[:limit]:
        if not isinstance(entry, str):
            return None
        text = entry.strip()
        if text:
            items.append(text[:item_limit])
    return items


def _guess_tickers(text: str, hints: list[str]) -> list[str]:
    found: list[str] = []
    for hint in hints:
        normalized = normalize_ticker(hint)
        if normalized and normalized not in found:
            found.append(normalized)
    for alias, ticker in ALIASES:
        if has_term(text, alias) and ticker not in found:
            found.append(ticker)
    for match in re.finditer(r"[（(](\d{4,6})[)）]", text):
        code = match.group(1)
        if code not in found:
            found.append(code)
    for symbol in US_SYMBOLS:
        if has_term(text, symbol) and symbol not in found:
            found.append(symbol)
    return found[:6]


def _heuristic_reason(event_type: str, topics: list[str], tickers: list[str], official: bool) -> str:
    bits: list[str] = []
    if official:
        bits.append("official filing")
    if tickers:
        bits.append("mentions " + ", ".join(tickers[:3]))
    if event_type != "other":
        bits.append(f"looks like a {event_type}")
    if topics:
        bits.append("topics: " + ", ".join(topics[:3]))
    if not bits:
        return "Keyword tagger found no strong match, so this stays a general market story."
    return "Keyword tagger: " + "; ".join(bits) + "."


def _apply(story: Story, tag: Tag, source: str) -> None:
    tickers: list[str] = []
    for ticker in [*story.hint_tickers, *tag.tickers]:
        normalized = normalize_ticker(ticker)
        if normalized and normalized not in tickers:
            tickers.append(normalized)
    story.tickers = tickers[:8]
    story.topics = list(tag.topics)
    story.event_type = tag.event_type
    story.magnitude = tag.magnitude
    story.model_novelty = tag.novelty
    story.reason = tag.reason
    story.tag_source = source


def _hash_story(story: Story) -> str:
    return hashlib.sha256(title_key(story.headline).encode("utf-8")).hexdigest()


def _tag_to_cache(tag: Tag) -> dict:
    return {
        "tag_source": "grok",
        "tickers": tag.tickers,
        "topics": tag.topics,
        "event_type": tag.event_type,
        "magnitude": tag.magnitude,
        "novelty": tag.novelty,
        "reason": tag.reason,
    }


def _tag_from_cache(payload: dict) -> Tag | None:
    try:
        return Tag(
            tickers=list(payload.get("tickers") or []),
            topics=list(payload.get("topics") or []),
            event_type=str(payload.get("event_type")),
            magnitude=float(payload["magnitude"]),
            novelty=float(payload["novelty"]),
            reason=str(payload.get("reason") or ""),
        )
    except (KeyError, TypeError, ValueError):
        return None


def _chunks(items: list[Story], size: int) -> list[list[Story]]:
    return [items[index : index + size] for index in range(0, len(items), size)]


def _load_cache(path: Path | None) -> dict:
    target = path or _default_cache_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    tags = data.get("tags") if isinstance(data, dict) else None
    return tags if isinstance(tags, dict) else {}


def _save_cache(path: Path | None, store: dict) -> None:
    target = path or _default_cache_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps({"version": 1, "tags": store}, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        return


def _default_cache_path() -> Path:
    return Path.home() / ".cache" / "grok-news-finder" / "tags.json"


_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
