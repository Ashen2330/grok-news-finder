# Grok News Finder

A small public web app that ranks **US and Taiwan market headlines** with weights you choose.

Big surprises stay visible. If a story is outside your usual topics, it is not deleted. A always-on **Magnitude** term can still carry it up the list. That is the whole point: the NVDA or Tesla plan story you were not watching for can still land near the top.

There are no accounts. Your topics, watchlist, and sliders live in the sidebar, in the URL, and in a JSON file you can download.

## What you see

- **Feed** — every loaded story, highest score first, with the chips that explain the rank.
- **Story** — the score split into parts, the filing link when the item is an SEC 8-K or a MOPS announcement, and an event study.
- **Settings** — what the sliders mean, plus download / upload of your setup.
- **About** — the same score rules, written next to the app.

The event study is a description of past prices. It is not a forecast and it is not investment advice.

## How the score works

Each story gets five numbers between 0 and 1. Your sliders are the weights:

```text
score = w_mag·Magnitude + w_watch·Watchlist + w_topic·Topics
      + w_react·Reaction + w_novel·Novelty
```

| Part | Default | What it measures |
| --- | --- | --- |
| Magnitude | 0.30, and it cannot go below 0.15 | How large and surprising the event looks. SEC 8-K and MOPS filings get a bump. |
| Watchlist | 0.25 | 1 if the ticker is on your list. 0.70 if it is a top holding of 0050 or 0052 (2330 is the heavy one). |
| Topics | 0.20 | The share of your topics the story touches. No overlap adds zero points. The row stays. |
| Reaction | 0.15 | The news-session move versus the index (SPY for the US, 0050.TW for Taiwan), plus volume versus the previous 20 sessions. A 3% abnormal move or 3× volume fills this part. |
| Novelty | 0.10 | Higher the first time a headline shows up. Lower when several feeds repeat it, or it is a few days old. |

The defaults add up to 1. If you push the sliders up, the score can go above 1. The order is what matters.

**Event date T** is the session that can trade the news. Before the cash close, T is that session. After the close (16:00 New York, 13:30 Taipei), or on a weekend or holiday, T is the next session.

On the story page, the 1-day, 5-day, and 20-day returns are simple close-to-close returns starting from the close before T. Abnormal return is the stock minus the index. Similar past news means an earlier headline with the same ticker and the same event type. When this refresh has fewer than three of those, the page says the history is thin.

## Sources

Feeds are free and were checked by hand. Each one is fetched on its own. If one is blocked, the others still load and the page says which one failed.

Stored fields are only the **headline, publisher, link, time, and a short snippet**.

- Google News RSS — US and Taiwan business topics, plus a search for your topics and your watchlist
- Yahoo Finance RSS — one feed per watchlist ticker. 0050 and 0052 come back empty, so those two are skipped
- Yahoo股市 — Taiwan market and US market
- SEC EDGAR current 8-K Atom — the request sends a contact email in the User-Agent
- TWSE MOPS 重大訊息 — `https://mopsov.twse.com.tw/nas/rss/mopsrss201001.xml`, which is Big5, not UTF-8
- 鉅亨 — headline, Taiwan stocks, and world stocks
- PR Newswire

Daily prices come from yfinance. GlobeNewswire, the Reuters agency feed, MoneyDJ, and the X API are not used.

## Tagging

With a key, the newest headlines go to the xAI Responses API (`grok-4.7` unless `XAI_MODEL` says otherwise). The model must answer with JSON that matches a fixed schema. The app parses that JSON and checks every field. It does not run the text as code. Results are cached by a hash of the headline.

With no key, or when the call fails, a keyword tagger fills in the same fields: tickers, event type (plan, deal, launch, earnings, other), magnitude, and a one-line reason. The feed still ranks.

## Run it locally

You need Python 3.11.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
streamlit run streamlit_app.py
```

Leave `XAI_API_KEY` empty if you only want the keyword tagger. Put your own email in `SEC_CONTACT_EMAIL` before you care about 8-K filings. SEC asks every automated client to name a contact.

Run the tests (they do not touch the network):

```bash
pip install -r requirements-dev.txt
pytest
ruff check .
```

`ruff` allows a blind `except Exception` only in `newsfinder/isolate.py`. That helper is the fail-soft boundary.

Write a digest file for a weekday morning around 07:30 Taipei, after the US close:

```bash
python scripts/write_digest.py --out digest.json
```

That file holds the top 8 stories, or one “quiet day” line if nothing loaded. The script does not post anywhere and does not commit the file.

## Deploy on Streamlit Community Cloud

1. Push this repo to GitHub.
2. Open [share.streamlit.io](https://share.streamlit.io), create an app, and set the main file to `streamlit_app.py`.
3. In the app’s Secrets box, paste the same keys as `.streamlit/secrets.toml.example`.
4. `runtime.txt` asks Cloud for Python 3.11.

The first load takes a bit. Feeds are cached for about 45 minutes. Moving a slider does not fetch them again. It only re-ranks.

## How the code is organized

Read it in this order if you have to explain it out loud.

1. `streamlit_app.py` is the entry point. It draws the sidebar and the menu (Feed, Story, Settings, About). `newsfinder/screens/` is those four screens. They call the library. They do not decide the rank.
2. `newsfinder/ui.py` is the sidebar and the 45-minute cache. The sliders are tied to the URL and kept for the whole visit, so changing pages does not reset them.
3. `newsfinder/sources.py` downloads every feed. A failure is recorded and the loop continues. MOPS is decoded as Big5 here. That catch, and the other fail-soft steps, go through `newsfinder/isolate.py`.
4. `newsfinder/dedup.py` merges copies of the same story (same URL, or almost the same title).
5. `newsfinder/tagger.py` asks Grok for JSON, checks it, and falls back to keywords. Search this file for `json.loads`. There is no `eval`.
6. `newsfinder/scoring.py` is the weighted sum. `rank_stories` returns every story it was given.
7. `newsfinder/market.py` decides the event date. `newsfinder/event_study.py` turns daily bars into 1/5/20-day returns.
8. `newsfinder/prices.py` reads yfinance. `newsfinder/holdings.py` is the static 0050 / 0052 top-holding list (snapshot 2026-12-04).
9. `newsfinder/digest.py` and `scripts/write_digest.py` build the top-8 file with the same scorer as the website.
10. `newsfinder/prefs.py` is the visitor’s topics, watchlist, and weights. `newsfinder/settings.py` reads the API key from the environment or Streamlit secrets.

A request walks that list from 3 to 7: fetch, dedupe, tag, price, score, draw.

## Tests

`pytest` covers the score math, the rule that an off-topic high-Magnitude story stays and can rank high, dedup, the Big5 MOPS parse, event-date rules, and Grok JSON validation plus the keyword fallback. Network calls are replaced with fakes.
