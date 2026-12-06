"""Event-study numbers for the story page.

1-day, 5-day, and 20-day simple returns start at the close before T
and end ``n`` sessions later. Abnormal return is the stock minus the
index over that same window. Similar stories are other tagged headlines
with the same ticker and event type. This describes the past. It is
not a forecast and it is not in the live score.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from newsfinder.holdings import HOLDINGS
from newsfinder.market import (
    benchmark_for,
    event_session,
    extend_sessions,
    market_of,
    normalize_ticker,
    yahoo_symbol,
)
from newsfinder.models import Bar, EventStudy, Horizon, Story
from newsfinder.textutil import title_tokens, title_key

DISCLAIMER = (
    "These figures describe what prices did around a headline. "
    "They are not a forecast and not investment advice. "
    "Fees are not included, and a past move does not cause the next one."
)

HORIZONS = (1, 5, 20)
THIN_HISTORY = 3


@dataclass
class SimilarNews:
    count: int
    how: str
    thin: bool
    message: str
    medians: dict[int, float | None]
    rows: list[Story]


def attach_studies(stories: list[Story], prices: dict[str, list[Bar]], watchlist: list[str]) -> None:
    for story in stories:
        story.study = build_event_study(story, prices, watchlist)


def build_event_study(
    story: Story,
    prices: dict[str, list[Bar]],
    watchlist: list[str],
) -> EventStudy:
    ticker = primary_ticker(story, watchlist)
    blank = _blank()
    if not ticker:
        return EventStudy(None, None, None, None, None, blank, "No ticker was tagged, so there is no stock window.")
    market = market_of(ticker)
    benchmark = benchmark_for(market)
    symbol = yahoo_symbol(ticker)
    stock_bars = prices.get(symbol) or []
    index_bars = prices.get(benchmark) or []
    if story.published is None:
        return EventStudy(
            ticker,
            benchmark,
            market,
            None,
            None,
            blank,
            "This story has no timestamp, so the event date is unknown.",
        )
    known = [bar.session for bar in stock_bars] or [bar.session for bar in index_bars]
    sessions = extend_sessions(known, story.published, market)
    event = event_session(story.published, sessions, market)
    horizons = []
    for days in HORIZONS:
        stock_return = forward_return(stock_bars, event, days) if event else None
        index_return = forward_return(index_bars, event, days) if event else None
        abnormal = None
        if stock_return is not None and index_return is not None:
            abnormal = stock_return - index_return
        horizons.append(Horizon(days, stock_return, index_return, abnormal))
    volume = volume_ratio(stock_bars, event) if event else None
    note = _note(symbol, benchmark, event, horizons)
    return EventStudy(ticker, benchmark, market, event, volume, horizons, note)


def indexed_window(
    stock_bars: list[Bar],
    index_bars: list[Bar],
    event: date | None,
    before: int = 5,
    after: int = 20,
) -> list[dict]:
    """Rebase stock and index to 100 at the close before T, for the sparkline."""

    if event is None:
        return []
    stock = sorted(stock_bars, key=lambda bar: bar.session)
    dates = [bar.session for bar in stock]
    if event not in dates:
        return []
    index = dates.index(event)
    if index < 1:
        return []
    base_close = stock[index - 1].close
    if base_close <= 0:
        return []
    index_by_day = {bar.session: bar.close for bar in index_bars}
    index_base = index_by_day.get(stock[index - 1].session)
    start = max(0, index - before)
    end = min(len(stock), index + after)
    rows = []
    for bar in stock[start:end]:
        row = {
            "session": bar.session.isoformat(),
            "Stock": 100.0 * bar.close / base_close,
        }
        index_close = index_by_day.get(bar.session)
        if index_base and index_close and index_base > 0:
            row["Index"] = 100.0 * index_close / index_base
        rows.append(row)
    return rows


def forward_return(bars: list[Bar], event: date | None, days: int) -> float | None:
    """Close[T + days - 1] / close[T - 1] - 1. Needs the prior close and ``days`` sessions."""

    if event is None:
        return None
    ordered = sorted(bars, key=lambda bar: bar.session)
    dates = [bar.session for bar in ordered]
    if event not in dates:
        return None
    index = dates.index(event)
    if index < 1:
        return None
    end = index - 1 + days
    if end >= len(ordered):
        return None
    start_price = ordered[index - 1].close
    end_price = ordered[end].close
    if start_price <= 0:
        return None
    return end_price / start_price - 1.0


def volume_ratio(bars: list[Bar], event: date | None, window: int = 20) -> float | None:
    """Event-session volume divided by the average of the previous sessions."""

    if event is None:
        return None
    ordered = sorted(bars, key=lambda bar: bar.session)
    dates = [bar.session for bar in ordered]
    if event not in dates:
        return None
    index = dates.index(event)
    previous = [
        bar.volume
        for bar in ordered[max(0, index - window) : index]
        if bar.volume is not None and bar.volume >= 0
    ]
    if len(previous) < 5:
        return None
    average = sum(previous) / len(previous)
    current = ordered[index].volume
    if average <= 0 or current is None:
        return None
    return current / average


def primary_ticker(story: Story, watchlist: list[str]) -> str | None:
    """Prefer a name the visitor holds, then a top ETF holding, then the first tag."""

    tickers = [normalize_ticker(ticker) for ticker in story.tickers]
    tickers = [ticker for ticker in tickers if ticker]
    if not tickers:
        return None
    watched = {normalize_ticker(item) for item in watchlist}
    watched.discard("")
    for ticker in tickers:
        if ticker in watched:
            return ticker
    held: set[str] = set()
    for item in watched:
        held.update(HOLDINGS.get(item, ()))
    for ticker in tickers:
        if ticker in held:
            return ticker
    return tickers[0]


def similar_news(story: Story, others: list[Story]) -> SimilarNews:
    ticker = story.study.ticker if story.study else primary_ticker(story, [])
    empty_medians = {days: None for days in HORIZONS}
    if not ticker:
        return SimilarNews(
            0,
            "",
            True,
            "No ticker was tagged, so there is no similar-news window.",
            empty_medians,
            [],
        )
    past = [other for other in others if _is_earlier(other, story) and _has_ticker(other, ticker)]
    same_type = [other for other in past if other.event_type == story.event_type]
    how = "same ticker and event type"
    chosen = list(same_type)
    if len(chosen) < THIN_HISTORY:
        words = title_tokens(title_key(story.headline))
        extra = []
        already = {item.story_id for item in chosen}
        for other in past:
            if other.story_id in already:
                continue
            overlap = words & title_tokens(title_key(other.headline))
            if len(overlap) >= 2:
                extra.append(other)
        if extra:
            chosen.extend(extra)
            how = "same ticker and event type, plus similar headlines"
    medians = {
        days: _median(
            [
                other.study.abnormal(days) if other.study else None
                for other in chosen
            ]
        )
        for days in HORIZONS
    }
    thin = len(chosen) < THIN_HISTORY
    message = _similar_message(len(chosen), thin, how)
    rows = sorted(chosen, key=_row_sort)[:5]
    return SimilarNews(len(chosen), how, thin, message, medians, rows)


def _similar_message(count: int, thin: bool, how: str) -> str:
    if count == 0:
        return "No earlier story in this refresh shares this ticker and event type. History is thin."
    noun = "story" if count == 1 else "stories"
    if thin:
        return (
            f"History is thin — only {count} similar {noun} in this refresh "
            f"({how}). Treat the median as a sketch, not a pattern."
        )
    return f"Median abnormal return across {count} similar stories ({how})."


def _is_earlier(other: Story, story: Story) -> bool:
    if other.story_id == story.story_id:
        return False
    other_day = other.study.event_date if other.study else None
    this_day = story.study.event_date if story.study else None
    if other_day and this_day:
        return other_day < this_day
    if other.published and story.published:
        return other.published < story.published
    return False


def _has_ticker(story: Story, ticker: str) -> bool:
    return ticker in {normalize_ticker(item) for item in story.tickers}


def _median(values: list[float | None]) -> float | None:
    numbers = sorted(value for value in values if value is not None)
    if not numbers:
        return None
    mid = len(numbers) // 2
    if len(numbers) % 2:
        return numbers[mid]
    return (numbers[mid - 1] + numbers[mid]) / 2


def _row_sort(story: Story) -> tuple:
    abnormal = story.study.abnormal(1) if story.study else None
    return (abnormal is None, story.headline.lower())


def _blank() -> list[Horizon]:
    return [Horizon(days, None, None, None) for days in HORIZONS]


def _note(symbol: str, benchmark: str, event: date | None, horizons: list[Horizon]) -> str:
    if event is None:
        return "No following session was found, so the window has no event date."
    notes = []
    if symbol == benchmark:
        notes.append("This ticker is the benchmark, so abnormal return stays near zero. The raw return is still shown.")
    if all(horizon.stock_return is None for horizon in horizons):
        notes.append("The event session is set, but the daily bars for that window are not in yet.")
    return " ".join(notes)
