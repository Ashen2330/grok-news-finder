"""About page: the score, the feeds, and what the event study is for."""

import streamlit as st

from newsfinder.event_study import DISCLAIMER
from newsfinder.ui import current_prefs


def page() -> None:
    current_prefs()

    st.title("About")
    st.write(
        "Grok News Finder ranks US and Taiwan market headlines with weights you set. "
        "It is a reader, not a broker. Nothing on this site is investment advice."
    )

    st.subheader("How the score works")
    st.code(
        "score = w_mag·Magnitude + w_watch·Watchlist + w_topic·Topics\n"
        "      + w_react·Reaction + w_novel·Novelty",
        language="text",
    )
    st.write(
        "Each component is from 0 to 1. Your sliders are the weights. "
        "Magnitude stays at or above 0.15, so a large off-topic story can still reach the top. "
        "Topics and the watchlist re-rank the list. They do not filter it."
    )
    st.markdown(
        """
- **Magnitude** comes from the tagger (Grok, or the keyword fallback). An SEC 8-K or a MOPS filing gets an extra bump.
- **Watchlist** is 1 for a ticker you typed. For 0050 (元大台灣50) and 0052 (富邦科技), a static list of top holdings — 2330 first — scores 0.70.
- **Topics** is the share of your labels the story hits. The defaults are big-company plans, deals, launches, AI, and chips.
- **Reaction** looks at the news session: absolute abnormal return versus SPY (US) or 0050.TW (Taiwan), and volume versus the previous 20 sessions. A 3% abnormal move or 3× volume fills that part of the scale.
- **Novelty** is high the first time a headline shows up, and lower when several feeds repeat it.
"""
    )
    st.write(
        "The event date T is the session that can trade the news. "
        "If the story hits after the cash close (16:00 New York, 13:30 Taipei) or on a closed day, T is the next session."
    )

    st.subheader("Event study")
    st.write(
        "The story page shows 1-day, 5-day, and 20-day simple returns for the stock and the index. "
        "Abnormal return is the stock minus the index. Similar past news means an earlier headline "
        "with the same ticker and the same event type (plan, deal, launch, earnings, or other). "
        "When fewer than three of those exist in this refresh, the page says the history is thin."
    )
    st.caption(DISCLAIMER)
    st.write("Those past returns are shown on the story. They are not part of the live score.")

    st.subheader("Sources")
    st.write(
        "Each feed is fetched on its own. A blocked or empty feed is marked in the source check "
        "and the rest of the page still ranks. Stored fields are the headline, publisher, link, time, and a short snippet."
    )
    st.markdown(
        """
- Google News RSS — US and Taiwan business topics, plus a search for your topics and your watchlist
- Yahoo Finance per-ticker RSS — skipped for 0050 and 0052, which come back empty
- Yahoo股市 — `tw-market` and `us-market`
- SEC EDGAR current 8-K Atom — sends a contact email in the User-Agent
- TWSE MOPS 重大訊息 — `mopsov.twse.com.tw`, XML in Big5
- 鉅亨 RSS — headline, tw_stock, and wd_stock
- PR Newswire RSS
"""
    )
    st.caption(
        "Prices are daily bars from yfinance. "
        "GlobeNewswire, the Reuters agency feed, MoneyDJ, and the X API are not used."
    )

    st.subheader("Tagging")
    st.write(
        "With an XAI_API_KEY, the newest headlines go to the xAI Responses API in batches. "
        "The model name comes from XAI_MODEL and defaults to grok-4.7. "
        "The reply has to be JSON matching a fixed schema. The app reads it with a JSON parser and checks the fields. "
        "It does not run the text as code. Tags are cached by a hash of the headline. "
        "With no key, or when a call fails, a keyword tagger fills in tickers, event type, magnitude, and a one-line reason."
    )

    st.subheader("Daily digest")
    st.write(
        "`python scripts/write_digest.py` writes digest.json using this same scorer. "
        "It keeps the top 8 stories, or a one-line quiet-day note when nothing loaded. "
        "The test workflow does not commit that file."
    )
