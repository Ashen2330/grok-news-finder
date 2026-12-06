"""Small text helpers shared by the fetcher, the deduper, and the tagger."""

from __future__ import annotations

import html
import re

_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
_NOT_WORD = re.compile(r"[^\w\s]", re.UNICODE)


def clean_text(value: str | None, limit: int = 280) -> str:
    """Turn a feed fragment into one plain line, then cut it off."""

    text = value or ""
    for _ in range(2):
        unescaped = html.unescape(text)
        if unescaped == text:
            break
        text = unescaped
    text = _TAG.sub(" ", text)
    text = _SPACE.sub(" ", text).strip()
    if limit > 0 and len(text) > limit:
        return text[: limit - 1].rstrip() + "…"
    return text


def has_term(text: str, term: str) -> bool:
    """Match a keyword. Short English words must sit on a word boundary.

    That stops "ai" from matching inside "said", while Chinese phrases
    still match as a substring.
    """

    if not text or not term:
        return False
    if any("\u4e00" <= char <= "\u9fff" for char in term):
        return term.lower() in text.lower()
    pattern = rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])"
    return re.search(pattern, text, flags=re.IGNORECASE) is not None


def title_key(title: str) -> str:
    """Lowercase headline with the Google News " - Publisher" tail removed."""

    text = clean_text(title, limit=400).lower()
    if " - " in text:
        head, tail = text.rsplit(" - ", 1)
        if head and 0 < len(tail) <= 40:
            text = head
    text = _NOT_WORD.sub(" ", text)
    return _SPACE.sub(" ", text).strip()


def title_tokens(key: str) -> set[str]:
    """Words plus Chinese character pairs, so short CJK titles still compare."""

    words = {word for word in key.split() if len(word) >= 2}
    cjk = "".join(char for char in key if "\u4e00" <= char <= "\u9fff")
    bigrams = {cjk[index : index + 2] for index in range(len(cjk) - 1)}
    return words | bigrams
