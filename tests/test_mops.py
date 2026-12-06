"""MOPS is Big5. One bad feed must not take the others down with it."""

from newsfinder.prefs import default_prefs
from newsfinder.sources import FeedError, build_specs, decode_xml, fetch_all, parse_feed
from newsfinder.sources import SourceSpec

MOPS_XML = """<?xml version='1.0' encoding='big5'?>
<rss version='2.0'>
  <channel>
    <title>公開資訊觀測站重大訊息</title>
    <item>
      <title>(2330)台積電-重大訊息</title>
      <link> <![CDATA[https://mopsov.twse.com.tw/mops/web/t05st02?h01=2330]]></link>
      <description> <![CDATA[公告董事會通過資本支出]]></description>
      <pubDate>Fri, 4 Dec 2026 16:01:00 +0800</pubDate>
    </item>
  </channel>
</rss>
"""


def test_parse_mops_big5_item():
    raw = MOPS_XML.encode("big5")
    text = decode_xml(raw)
    assert "台積電" in text
    assert "資本支出" in text
    stories = parse_feed(SourceSpec("mops", "TWSE MOPS 重大訊息", "https://mops.example"), raw)
    assert len(stories) == 1
    story = stories[0]
    assert story.publisher == "TWSE MOPS"
    assert story.is_official
    assert "2330" in story.hint_tickers
    assert "資本支出" in story.headline
    assert "資本支出" in story.snippet
    assert story.link.startswith("https://mopsov.twse.com.tw/")
    assert story.published is not None


def test_utf8_feed_still_parses():
    xml = """<?xml version='1.0' encoding='UTF-8'?>
    <rss version='2.0'><channel><item>
      <title>NVIDIA outlines an AI chip plan - Reuters</title>
      <link>https://example.com/nvda</link>
      <description>The company described a new plan.</description>
      <pubDate>Mon, 07 Dec 2026 15:00:00 GMT</pubDate>
    </item></channel></rss>
    """
    stories = parse_feed(
        SourceSpec("google_business_us", "Google", "https://news.google.com"),
        xml.encode("utf-8"),
    )
    assert stories[0].headline == "NVIDIA outlines an AI chip plan"
    assert stories[0].publisher == "Reuters"


def test_default_specs_skip_empty_yahoo_etf_feeds():
    ids = [spec.id for spec in build_specs(default_prefs())]
    assert "mops" in ids
    assert "sec_8k" in ids
    assert "cnyes_headline" in ids
    assert "prnewswire" in ids
    assert "yahoo_finance_0050" not in ids
    assert "yahoo_finance_0052" not in ids
    assert "google_watch_0050" in ids
    prefs = default_prefs()
    prefs = type(prefs)(topics=prefs.topics, watchlist=["0050", "NVDA"], weights=prefs.weights)
    ids = [spec.id for spec in build_specs(prefs)]
    assert "yahoo_finance_NVDA" in ids


def test_one_broken_feed_does_not_drop_the_others():
    seen_agents = {}

    def getter(url, headers, timeout=15):
        seen_agents[url] = headers.get("User-Agent", "")
        if "mopsov.twse.com.tw" in url:
            return MOPS_XML.encode("big5")
        if "sec.gov" in url:
            return b"<html><title>blocked</title><body>no feed</body></html>"
        raise FeedError("down")

    stories, statuses = fetch_all(
        default_prefs(),
        contact_email="student@example.com",
        getter=getter,
    )
    assert any("2330" in story.hint_tickers for story in stories)
    assert any(status.ok and status.count == 1 for status in statuses)
    assert any(not status.ok for status in statuses)
    sec = next(status for status in statuses if status.source_id == "sec_8k")
    assert sec.ok is False
    sec_agent = next(agent for url, agent in seen_agents.items() if "sec.gov" in url)
    assert sec_agent == "Grok News Finder student@example.com"
