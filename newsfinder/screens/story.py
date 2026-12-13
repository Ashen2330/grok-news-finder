"""Story page: score breakdown, filing link, and the event study."""

import pandas as pd
import streamlit as st

from newsfinder.event_study import DISCLAIMER, indexed_window, similar_news
from newsfinder.isolate import isolate
from newsfinder.market import yahoo_symbol
from newsfinder.prices import bars_from_payload
from newsfinder.scoring import breakdown
from newsfinder.ui import chips_markdown, current_prefs, format_pct, format_time, load_ranked, source_label


def page() -> None:
    prefs = current_prefs()
    errors: list[Exception] = []

    def _failed(_step: str, exc: Exception) -> None:
        errors.append(exc)

    loaded = isolate("story refresh", lambda: load_ranked(prefs), None, on_error=_failed)
    if errors:
        corpus, ranked, error = {}, [], str(errors[0])
    else:
        corpus, ranked = loaded
        error = ""

    st.title("Story")
    st.caption(DISCLAIMER)

    if error:
        st.error("The refresh failed, so this page has no story to open.")
        st.caption(error)
        return
    if not ranked:
        st.info("The feed is empty this refresh, so there is no story to open.")
        return

    by_id = {story.story_id: story for story in ranked}
    requested = st.query_params.get("story") or st.session_state.get("story_id")
    if requested not in by_id:
        requested = ranked[0].story_id
    if st.session_state.get("story_pick") not in by_id:
        st.session_state.story_pick = requested

    def _remember() -> None:
        st.session_state["story_id"] = st.session_state.story_pick
        st.query_params["story"] = st.session_state.story_pick

    labels = {story.story_id: f"{story.score:.2f} · {story.headline[:90]}" for story in ranked}
    st.selectbox(
        "Story",
        options=list(labels),
        format_func=lambda story_id: labels[story_id],
        key="story_pick",
        on_change=_remember,
    )
    story = by_id.get(st.session_state.story_pick, ranked[0])

    st.subheader(story.headline)
    st.write(f"[Open the original]({story.link})")
    tickers = ", ".join(story.tickers) or "no ticker"
    st.caption(
        f"{story.publisher} · {source_label(story)} · {format_time(story.published)} · {tickers}"
    )
    if story.snippet:
        st.write(story.snippet)
    if story.reason:
        st.write(story.reason)
    st.markdown(chips_markdown(story.why))
    st.metric("Score", f"{story.score:.2f}")

    if story.components is not None:
        st.markdown("**Score breakdown**")
        rows = []
        for row in breakdown(story.components, prefs.weights):
            rows.append(
                {
                    "Part": row["part"],
                    "Weight": f"{row['weight']:.2f}",
                    "Component (0–1)": f"{row['component']:.2f}",
                    "Points": f"{row['points']:.3f}",
                }
            )
        st.dataframe(rows, hide_index=True, width="stretch")
        st.caption("Points are weight times component. They add up to the score.")

    if story.is_official:
        st.write(f"Official filing: [{story.publisher}]({story.link})")

    study = story.study
    st.markdown("**Event study**")
    if study is None or study.ticker is None:
        st.write("No ticker was tagged, so there is no price window.")
    else:
        when = study.event_date.isoformat() if study.event_date else "unknown"
        market = "Taiwan" if study.market == "TW" else "US"
        st.write(
            f"Ticker {study.ticker} on the {market} calendar. "
            f"Benchmark {study.benchmark}. Event date T = {when}."
        )
        if study.note:
            st.caption(study.note)
        table = []
        for horizon in study.horizons:
            table.append(
                {
                    "Window": f"{horizon.days}-day",
                    "Stock": format_pct(horizon.stock_return),
                    "Index": format_pct(horizon.index_return),
                    "Abnormal": format_pct(horizon.abnormal_return),
                }
            )
        st.dataframe(table, hide_index=True, width="stretch")
        volume = "—" if study.volume_ratio is None else f"{study.volume_ratio:.2f}× the recent average"
        st.caption(f"Event-session volume: {volume}. The 1-day abnormal return is what Reaction uses.")
        prices = bars_from_payload(corpus.get("prices"))
        chart = indexed_window(
            prices.get(yahoo_symbol(study.ticker)) or [],
            prices.get(study.benchmark or "") or [],
            study.event_date,
        )
        if len(chart) >= 2:
            frame = pd.DataFrame(chart).set_index("session")
            st.line_chart(frame, height=240)
            st.caption("Both lines are rebased to 100 at the close before T.")

    st.markdown("**Similar past news**")
    similar = similar_news(story, ranked)
    st.write(similar.message)
    if similar.rows:
        median_bits = []
        for days in (1, 5, 20):
            median_bits.append(f"{days}-day median abnormal {format_pct(similar.medians.get(days))}")
        st.caption(" · ".join(median_bits) + f" · {similar.count} stories · {similar.how}")
        past_rows = []
        for other in similar.rows:
            past_rows.append(
                {
                    "Headline": other.headline,
                    "Event": other.event_type,
                    "T": other.study.event_date.isoformat() if other.study and other.study.event_date else "—",
                    "1-day abnormal": format_pct(other.study.abnormal(1) if other.study else None),
                    "Link": other.link,
                }
            )
        st.dataframe(past_rows, hide_index=True, width="stretch")

    st.caption(DISCLAIMER)
