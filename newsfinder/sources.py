"""Fetch the free feeds and turn each item into a story.

One broken feed records an error and the rest continue. Items keep a
headline, publisher, link, time, and a short snippet. Nothing else from
the feed is stored.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlencode

import feedparser
import requests

from newsfinder.isolate import isolate
from newsfinder.market import normalize_ticker, yahoo_symbol
from newsfinder.models import SourceStatus, Story
from newsfinder.prefs import UserPrefs
from newsfinder.textutil import clean_text

APP_UA = "grok-news-finder/0.1 (educational market-news reader)"
MOPS_URL = "https://mopsov.twse.com.tw/nas/rss/mopsrss201001.xml"
SEC_URL = (
    "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K"
    "&company=&dateb=&owner=include&start=0&count=40&output=atom"
)
MAX_ITEMS = 60
# Yahoo Finance RSS is empty for these ETFs. Google, 鉅亨, and MOPS cover them.
YAHOO_FINANCE_SKIP = {"0050", "0052"}

_DEFAULT_PUBLISHER = {
    "yahoo_tw_market": "Yahoo股市",
    "yahoo_us_market": "Yahoo股市",
    "cnyes_headline": "鉅亨",
    "cnyes_tw_stock": "鉅亨",
    "cnyes_wd_stock": "鉅亨",
    "prnewswire": "PR Newswire",
    "sec_8k": "SEC",
    "mops": "TWSE MOPS",
}


class FeedError(RuntimeError):
    """A single source failed. The caller keeps going."""


@dataclass(frozen=True)
class SourceSpec:
    id: str
    label: str
    url: str
    hint_ticker: str | None = None


def build_specs(prefs: UserPrefs) -> list[SourceSpec]:
    """Broad market feeds always run. Topic and watchlist searches only add rows."""

    specs = [
        SourceSpec(
            "google_business_us",
            "Google News US business",
            "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=en-US&gl=US&ceid=US:en",
        ),
        SourceSpec(
            "google_business_tw",
            "Google News Taiwan business",
            "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=zh-TW&gl=TW&ceid=TW:zh-Hant",
        ),
        SourceSpec(
            "google_topic_us",
            "Google News US search",
            _google_search(_topic_query(prefs.topics, "US"), "en-US", "US", "US:en"),
        ),
        SourceSpec(
            "google_topic_tw",
            "Google News Taiwan search",
            _google_search(_topic_query(prefs.topics, "TW"), "zh-TW", "TW", "TW:zh-Hant"),
        ),
        SourceSpec("yahoo_tw_market", "Yahoo股市 台股", "https://tw.stock.yahoo.com/rss?category=tw-market"),
        SourceSpec("yahoo_us_market", "Yahoo股市 美股", "https://tw.stock.yahoo.com/rss?category=us-market"),
        SourceSpec("sec_8k", "SEC 8-K", SEC_URL),
        SourceSpec("mops", "TWSE MOPS 重大訊息", MOPS_URL),
        SourceSpec("cnyes_headline", "鉅亨 頭條", "https://news.cnyes.com/rss/v1/news/category/headline"),
        SourceSpec("cnyes_tw_stock", "鉅亨 台股", "https://news.cnyes.com/rss/v1/news/category/tw_stock"),
        SourceSpec("cnyes_wd_stock", "鉅亨 國際股", "https://news.cnyes.com/rss/v1/news/category/wd_stock"),
        SourceSpec("prnewswire", "PR Newswire", "https://www.prnewswire.com/rss/news-releases-list.rss"),
    ]
    seen: set[str] = set()
    for raw in prefs.watchlist:
        ticker = normalize_ticker(raw)
        if not ticker or ticker in seen:
            continue
        seen.add(ticker)
        if len(seen) > 6:
            break
        specs.append(
            SourceSpec(
                f"google_watch_{_safe(ticker)}",
                f"Google News {ticker}",
                _watch_search(ticker),
                hint_ticker=ticker,
            )
        )
        if ticker in YAHOO_FINANCE_SKIP:
            continue
        symbol = yahoo_symbol(ticker)
        if not symbol:
            continue
        specs.append(
            SourceSpec(
                f"yahoo_finance_{_safe(ticker)}",
                f"Yahoo Finance {symbol}",
                "https://feeds.finance.yahoo.com/rss/2.0/headline?"
                + urlencode({"s": symbol, "region": "US", "lang": "en-US"}),
                hint_ticker=ticker,
            )
        )
    return specs


def fetch_all(
    prefs: UserPrefs,
    contact_email: str,
    getter=None,
    specs: list[SourceSpec] | None = None,
) -> tuple[list[Story], list[SourceStatus]]:
    """Download in parallel, parse one by one. A failure becomes a status row."""

    getter = getter or http_get
    chosen = specs if specs is not None else build_specs(prefs)
    downloaded: list[tuple[SourceSpec, bytes | None, str]] = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {
            pool.submit(getter, spec.url, _headers(spec, contact_email), 15): spec
            for spec in chosen
        }
        for future in as_completed(futures):
            spec = futures[future]
            downloaded.append(_download_feed(spec, future))

    stories: list[Story] = []
    statuses: list[SourceStatus] = []
    for spec, content, error in downloaded:
        if error or content is None:
            statuses.append(SourceStatus(spec.id, spec.label, False, 0, error or "no response"))
            continue
        items, parse_error = _parse_feed(spec, content)
        if parse_error or items is None:
            statuses.append(SourceStatus(spec.id, spec.label, False, 0, parse_error or "no response"))
            continue
        stories.extend(items)
        statuses.append(SourceStatus(spec.id, spec.label, True, len(items), ""))
    statuses.sort(key=lambda status: status.label)
    return stories, statuses


def _download_feed(spec: SourceSpec, future) -> tuple[SourceSpec, bytes | None, str]:
    """One feed download. A failure is an error string, not a raised exception."""

    errors: list[str] = []

    def _pull() -> tuple[SourceSpec, bytes, str]:
        return (spec, future.result(), "")

    def _failed(_step: str, exc: Exception) -> None:
        errors.append(_short_error(exc))

    row = isolate(f"download {spec.id}", _pull, None, on_error=_failed)
    if errors or row is None:
        return (spec, None, errors[0] if errors else "no response")
    return row


def _parse_feed(spec: SourceSpec, content: bytes) -> tuple[list[Story] | None, str]:
    """Stories from one feed, or an error string when parsing fails."""

    errors: list[str] = []

    def _failed(_step: str, exc: Exception) -> None:
        errors.append(_short_error(exc))

    items = isolate(f"parse {spec.id}", lambda: parse_feed(spec, content), None, on_error=_failed)
    if errors:
        return None, errors[0]
    return items, ""


def http_get(url: str, headers: dict, timeout: float = 15) -> bytes:
    response = requests.get(url, headers=headers, timeout=timeout)
    if response.status_code >= 400:
        raise FeedError(f"HTTP {response.status_code}")
    return response.content


def parse_feed(spec: SourceSpec, content: bytes) -> list[Story]:
    text = decode_xml(content)
    if not _looks_like_feed(text):
        raise FeedError("source returned a web page instead of a feed")
    parsed = feedparser.parse(text)
    entries = list(parsed.entries or [])
    if not entries and getattr(parsed, "bozo", False):
        raise FeedError("could not parse the feed")
    stories: list[Story] = []
    for entry in entries[:MAX_ITEMS]:
        story = _story_from_entry(spec, entry)
        if story is not None:
            stories.append(story)
    return stories


def decode_xml(content: bytes) -> str:
    """Honor a Big5 declaration. MOPS publishes 重大訊息 in Big5, not UTF-8."""

    head = content[:600].lower()
    if b"big5" in head or b"cp950" in head or b"ms950" in head:
        text = content.decode("cp950", errors="replace")
    elif b"iso-8859-1" in head or b"latin-1" in head:
        text = content.decode("iso-8859-1", errors="replace")
    else:
        text = content.decode("utf-8", errors="replace")
    return re.sub(
        r"(<\?xml[^>]*encoding=['\"])[^'\"]+(['\"])",
        r"\1utf-8\2",
        text,
        count=1,
        flags=re.IGNORECASE,
    )


def _story_from_entry(spec: SourceSpec, entry) -> Story | None:
    raw_title = clean_text(entry.get("title"), limit=300)
    summary = clean_text(
        entry.get("summary") or entry.get("description") or "",
        limit=280,
    )
    link = _entry_link(entry)
    if not raw_title and not link:
        return None
    publisher = _publisher(spec, entry, raw_title)
    headline = raw_title or summary
    if spec.id.startswith("google"):
        headline, google_publisher = _split_google_title(raw_title)
        publisher = google_publisher or publisher
    if spec.id == "mops" and summary and summary not in headline:
        headline = clean_text(f"{raw_title}：{summary}", limit=240)
    hints = _hint_tickers(spec, f"{headline} {raw_title}")
    return Story(
        headline=headline,
        publisher=publisher,
        link=link,
        published=_entry_time(entry),
        snippet=summary,
        source_id=spec.id,
        hint_tickers=hints,
    )


def _publisher(spec: SourceSpec, entry, title: str) -> str:
    if spec.id == "sec_8k":
        return "SEC"
    if spec.id == "mops":
        return "TWSE MOPS"
    source = entry.get("source")
    if isinstance(source, dict) and source.get("title"):
        return clean_text(str(source.get("title")), limit=80)
    source_title = getattr(source, "title", None)
    if source_title:
        return clean_text(str(source_title), limit=80)
    author = entry.get("author") or entry.get("dc_creator")
    if author:
        return clean_text(str(author), limit=80)
    if spec.id.startswith("yahoo_finance"):
        return "Yahoo Finance"
    return _DEFAULT_PUBLISHER.get(spec.id, spec.label)


def _split_google_title(title: str) -> tuple[str, str | None]:
    if " - " not in title:
        return title, None
    head, tail = title.rsplit(" - ", 1)
    head, tail = head.strip(), tail.strip()
    if head and tail and len(tail) <= 60:
        return head, tail
    return title, None


def _entry_link(entry) -> str:
    link = entry.get("link")
    if isinstance(link, str) and link.strip():
        return link.strip()
    for item in entry.get("links") or []:
        href = item.get("href") if isinstance(item, dict) else getattr(item, "href", "")
        if href:
            return str(href).strip()
    return ""


def _entry_time(entry) -> datetime | None:
    for key in ("published_parsed", "updated_parsed"):
        parsed = entry.get(key)
        if not parsed:
            continue
        try:
            return datetime(*parsed[:6], tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
    return None


def _hint_tickers(spec: SourceSpec, text: str) -> list[str]:
    found: list[str] = []
    if spec.hint_ticker:
        found.append(normalize_ticker(spec.hint_ticker))
    for match in re.finditer(r"[（(](\d{4,6})[)）]", text):
        code = match.group(1)
        if code not in found:
            found.append(code)
    return [item for item in found if item]


def _headers(spec: SourceSpec, contact_email: str) -> dict[str, str]:
    if spec.id == "sec_8k":
        # SEC rejects clients that do not name themselves and an email.
        email = (contact_email or "student@example.com").strip()
        return {
            "User-Agent": f"Grok News Finder {email}",
            "Accept": "application/atom+xml,application/xml,text/xml",
        }
    return {
        "User-Agent": APP_UA,
        "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.8",
    }


def _looks_like_feed(text: str) -> bool:
    sample = text.lstrip()[:1500].lower()
    return "<rss" in sample or "<feed" in sample or "<rdf:" in sample


def _google_search(query: str, hl: str, gl: str, ceid: str) -> str:
    return "https://news.google.com/rss/search?" + urlencode(
        {"q": query, "hl": hl, "gl": gl, "ceid": ceid}
    )


def _topic_query(topics: list[str], market: str) -> str:
    words = [topic.strip() for topic in topics if topic.strip()][:6]
    if not words:
        words = ["台股"] if market == "TW" else ["stock market"]
    joined = " OR ".join(words)
    if market == "TW":
        return f"({joined}) 台股"
    return f"({joined}) stock OR shares"


def _watch_search(ticker: str) -> str:
    if ticker.isdigit():
        return _google_search(f"{ticker} 台股", "zh-TW", "TW", "TW:zh-Hant")
    return _google_search(f"{ticker} stock", "en-US", "US", "US:en")


def _safe(ticker: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "", ticker) or "x"


def _short_error(exc: Exception) -> str:
    text = str(exc).strip() or exc.__class__.__name__
    return text[:180]
