"""The same story from two feeds becomes one row. Distinct stories stay."""

from newsfinder.dedup import deduplicate, url_key
from newsfinder.models import Story
from tests.helpers import make_story


def test_tracking_parameters_do_not_split_one_url():
    left = url_key("https://www.Example.com/news/1?utm_source=rss&id=9")
    right = url_key("https://example.com/news/1?id=9&oc=5")
    assert left == right


def test_same_url_collapses_even_when_titles_differ():
    first = make_story(
        headline="Alpha headline about a factory",
        link="https://www.Example.com/news/1?utm_source=rss",
        source_id="google_business_us",
    )
    second = make_story(
        headline="Completely different wording for the same link",
        link="https://example.com/news/1",
        source_id="cnyes_wd_stock",
        snippet="A longer snippet that should survive the merge because it has more words.",
    )
    merged = deduplicate([first, second])
    assert len(merged) == 1
    assert set(merged[0].source_ids) == {"google_business_us", "cnyes_wd_stock"}
    assert "longer snippet" in merged[0].snippet


def test_similar_titles_merge_and_keep_the_official_link():
    google = make_story(
        headline="TSMC raises its Arizona capex plan - Reuters",
        link="https://news.google.com/rss/articles/abc",
        publisher="Reuters",
        source_id="google_business_us",
        published=make_story().published,
    )
    mops = make_story(
        headline="TSMC raises its Arizona capex plan",
        link="https://mopsov.twse.com.tw/mops/web/t05st02?h01=2330",
        publisher="TWSE MOPS",
        source_id="mops",
        hint_tickers=["2330"],
    )
    merged = deduplicate([google, mops])
    assert len(merged) == 1
    assert merged[0].source_id == "mops"
    assert merged[0].link.startswith("https://mopsov.twse.com.tw/")
    assert merged[0].is_official
    assert "2330" in merged[0].hint_tickers


def test_distinct_stories_and_distinct_mops_links_stay_separate():
    tesla = make_story(
        headline="Tesla cuts prices across China this quarter",
        link="https://news.example/tesla",
    )
    tsmc = make_story(
        headline="TSMC lifts its Arizona factory budget again",
        link="https://news.example/tsmc",
    )
    first_filing = make_story(
        headline="(2330)台積電-重大訊息：公告甲",
        link="https://mopsov.twse.com.tw/mops/web/t05st02?i=0&h01=2330",
        source_id="mops",
    )
    second_filing = make_story(
        headline="(2454)聯發科-重大訊息：公告乙",
        link="https://mopsov.twse.com.tw/mops/web/t05st02?i=1&h01=2454",
        source_id="mops",
    )
    merged = deduplicate([tesla, tsmc, first_filing, second_filing])
    assert len(merged) == 4
    assert {story.link for story in merged} == {
        tesla.link,
        tsmc.link,
        first_filing.link,
        second_filing.link,
    }


def test_dedup_output_can_be_ranked_without_dropping_rows():
    from newsfinder.prefs import default_prefs
    from newsfinder.scoring import rank_stories

    stories = [
        make_story(headline="One unique ship delay", link="https://example.com/a", story_id="a"),
        make_story(headline="Another unique mine update", link="https://example.com/b", story_id="b"),
    ]
    ranked = rank_stories(deduplicate(stories), default_prefs())
    assert len(ranked) == len(stories)
