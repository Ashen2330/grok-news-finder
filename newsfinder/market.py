"""Trading sessions and the event date T.

T is the session that can trade the news. If the story arrives after the
cash close, or on a day the market is shut, T is the next session.

US cash close: 16:00 America/New_York.
Taiwan cash close: 13:30 Asia/Taipei.
A timestamp before the close on a real session stays on that session,
including pre-market headlines.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

US = "US"
TW = "TW"

US_TZ = ZoneInfo("America/New_York")
TW_TZ = ZoneInfo("Asia/Taipei")

CLOSE = {
    US: time(16, 0),
    TW: time(13, 30),
}
TIMEZONE = {
    US: US_TZ,
    TW: TW_TZ,
}


def normalize_ticker(value: str) -> str:
    text = (value or "").strip().upper().replace(" ", "")
    for suffix in (".TW", ".TWO", ".US"):
        if text.endswith(suffix):
            text = text[: -len(suffix)]
    return text


def market_of(ticker: str) -> str:
    """Taiwan codes are digits (2330, 0050). Everything else is treated as US."""

    return TW if normalize_ticker(ticker).isdigit() else US


def yahoo_symbol(ticker: str) -> str:
    """Symbol yfinance understands. Taiwan codes use the .TW suffix."""

    normalized = normalize_ticker(ticker)
    if not normalized:
        return ""
    if normalized.isdigit():
        return f"{normalized}.TW"
    return normalized


def benchmark_for(market: str) -> str:
    return "0050.TW" if market == TW else "SPY"


def event_session(
    published: datetime,
    sessions: list[date] | tuple[date, ...],
    market: str,
) -> date | None:
    """Pick T from an explicit session calendar.

    ``sessions`` is the exchange's open days. A holiday is simply a date
    that is not in the list. The clock is compared in that market's timezone.
    """

    if market not in CLOSE:
        raise ValueError(f"unknown market {market}")
    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    local = published.astimezone(TIMEZONE[market])
    day = local.date()
    ordered = sorted(set(sessions))
    if not ordered:
        return None
    open_days = set(ordered)
    if day in open_days and local.time() < CLOSE[market]:
        return day
    for session in ordered:
        if session > day:
            return session
    return None


def extend_sessions(known: list[date], published: datetime, market: str) -> list[date]:
    """Past sessions from prices, plus weekdays after the last bar.

    Price history stops at the last close. A headline after that close still
    needs a next session so T can land on Monday. Future holidays are not
    in the file, so a weekday after the last bar is only a best guess.
    """

    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    local_day = published.astimezone(TIMEZONE[market]).date()
    future_end = local_day + timedelta(days=12)
    known_days = sorted(set(known))
    if not known_days:
        return _weekdays(local_day - timedelta(days=7), future_end)
    extra: list[date] = []
    cursor = known_days[-1] + timedelta(days=1)
    end = max(known_days[-1], future_end)
    while cursor <= end:
        if cursor.weekday() < 5:
            extra.append(cursor)
        cursor += timedelta(days=1)
    return known_days + extra


def _weekdays(start: date, end: date) -> list[date]:
    days: list[date] = []
    cursor = start
    while cursor <= end:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor += timedelta(days=1)
    return days
