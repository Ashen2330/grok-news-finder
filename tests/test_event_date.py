"""Event date T: same session before the close, next session after it or on a holiday."""

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from newsfinder.event_study import forward_return, indexed_window, similar_news, volume_ratio
from newsfinder.market import TW, US, event_session, extend_sessions
from newsfinder.models import Bar, EventStudy, Horizon
from tests.helpers import make_story

UTC = timezone.utc
NY = ZoneInfo("America/New_York")
TAIPEI = ZoneInfo("Asia/Taipei")

# Wednesday 9 Dec 2026 is left out on purpose. It is the holiday in this calendar.
SESSIONS = [
    date(2026, 12, 7),
    date(2026, 12, 8),
    date(2026, 12, 10),
    date(2026, 12, 11),
]


def test_us_close_weekend_and_holiday():
    assert event_session(datetime(2026, 12, 8, 15, 59, tzinfo=NY), SESSIONS, US) == date(2026, 12, 8)
    assert event_session(datetime(2026, 12, 8, 16, 0, tzinfo=NY), SESSIONS, US) == date(2026, 12, 10)
    assert event_session(datetime(2026, 12, 9, 11, 0, tzinfo=NY), SESSIONS, US) == date(2026, 12, 10)
    assert event_session(datetime(2026, 12, 5, 18, 0, tzinfo=NY), SESSIONS, US) == date(2026, 12, 7)
    assert event_session(datetime(2026, 12, 11, 17, 0, tzinfo=NY), SESSIONS, US) is None
    # 21:00 UTC is 16:00 in New York on this December date.
    assert event_session(datetime(2026, 12, 7, 21, 0, tzinfo=UTC), SESSIONS, US) == date(2026, 12, 8)


def test_taiwan_close():
    assert event_session(datetime(2026, 12, 7, 13, 29, tzinfo=TAIPEI), SESSIONS, TW) == date(2026, 12, 7)
    assert event_session(datetime(2026, 12, 7, 13, 30, tzinfo=TAIPEI), SESSIONS, TW) == date(2026, 12, 8)
    assert event_session(datetime(2026, 12, 6, 20, 0, tzinfo=TAIPEI), SESSIONS, TW) == date(2026, 12, 7)


def test_same_instant_uses_the_market_clock():
    stamp = datetime(2026, 12, 7, 6, 30, tzinfo=UTC)
    assert event_session(stamp, SESSIONS, US) == date(2026, 12, 7)
    assert event_session(stamp, SESSIONS, TW) == date(2026, 12, 8)


def test_extend_sessions_reaches_the_next_weekday_after_the_last_bar():
    friday = date(2026, 12, 4)
    published = datetime(2026, 12, 4, 14, 0, tzinfo=TAIPEI)
    sessions = extend_sessions([friday], published, TW)
    assert event_session(published, sessions, TW) == date(2026, 12, 7)
    sunday = datetime(2026, 12, 6, 12, 0, tzinfo=TAIPEI)
    assert event_session(sunday, extend_sessions([friday], sunday, TW), TW) == date(2026, 12, 7)


def test_forward_returns_abnormal_and_volume():
    stock = []
    index = []
    for offset in range(25):
        session = date(2026, 1, 5) + _business_offset(offset)
        stock.append(Bar(session, close=100 + offset, volume=100))
        index.append(Bar(session, close=50, volume=10))
    stock[20] = Bar(stock[20].session, close=stock[20].close, volume=300)
    event = stock[20].session
    one_day = forward_return(stock, event, 1)
    assert one_day == (120 / 119) - 1
    five_day = forward_return(stock, event, 5)
    assert five_day == (124 / 119) - 1
    assert forward_return(stock, event, 20) is None
    assert forward_return(index, event, 1) == 0
    assert volume_ratio(stock, event) == 3
    chart = indexed_window(stock, index, event)
    assert chart[0]["Stock"] > 0
    prior = next(row for row in chart if row["session"] == stock[19].session.isoformat())
    assert prior["Stock"] == 100
    assert prior["Index"] == 100


def test_similar_history_says_when_it_is_thin():
    current = make_story(
        story_id="now",
        tickers=["2330"],
        event_type="plan",
        headline="台積電宣布擴大資本支出",
        published=datetime(2026, 12, 7, 1, 0, tzinfo=UTC),
    )
    current.study = EventStudy("2330", "0050.TW", "TW", date(2026, 12, 7), None, _horizons(0.01), "")
    earlier = make_story(
        story_id="old",
        tickers=["2330"],
        event_type="plan",
        headline="台積電宣布上一季資本支出",
        published=datetime(2026, 11, 1, 1, 0, tzinfo=UTC),
    )
    earlier.study = EventStudy("2330", "0050.TW", "TW", date(2026, 11, 2), None, _horizons(0.04), "")
    other_type = make_story(
        story_id="earn",
        tickers=["2330"],
        event_type="earnings",
        headline="季度財報出爐",
        published=datetime(2026, 10, 1, 1, 0, tzinfo=UTC),
    )
    other_type.study = EventStudy("2330", "0050.TW", "TW", date(2026, 10, 2), None, _horizons(-0.02), "")
    result = similar_news(current, [current, earlier, other_type])
    assert result.count == 1
    assert result.thin
    assert "thin" in result.message.lower()
    assert result.medians[1] == 0.04
    assert result.rows[0].story_id == "old"


def _horizons(one_day: float) -> list[Horizon]:
    return [
        Horizon(1, one_day, 0.0, one_day),
        Horizon(5, None, None, None),
        Horizon(20, None, None, None),
    ]


def _business_offset(offset: int) -> "object":
    from datetime import timedelta

    day = date(2026, 1, 5)
    cursor = day
    seen = 0
    while seen < offset:
        cursor += timedelta(days=1)
        if cursor.weekday() < 5:
            seen += 1
    return cursor - day
