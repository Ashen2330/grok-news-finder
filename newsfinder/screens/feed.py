"""Feed: every loaded story, highest score first."""

import streamlit as st

from newsfinder.isolate import isolate
from newsfinder.ui import (
    chips_markdown,
    corpus_statuses,
    current_prefs,
    format_time,
    load_ranked,
    open_story,
    source_label,
    tagger_caption,
)


def page() -> None:
    prefs = current_prefs()
    errors: list[Exception] = []

    def _failed(_step: str, exc: Exception) -> None:
        errors.append(exc)

    loaded = isolate("feed refresh", lambda: load_ranked(prefs), None, on_error=_failed)
    if errors:
        corpus, ranked, error = {"statuses": [], "tagger": "heuristic"}, [], str(errors[0])
    else:
        corpus, ranked = loaded
        error = ""

    st.title("Grok News Finder")
    st.write(
        "US and Taiwan market headlines, ordered by your weights. "
        "A topic miss or a ticker you do not hold lowers a score. The story stays on the page."
    )

    if error:
        st.error("The refresh failed before a ranking could be built.")
        st.caption(error)

    statuses = corpus_statuses(corpus)
    failed = [status for status in statuses if not status.ok]
    loaded = [status for status in statuses if status.ok]
    st.caption(
        f"{len(loaded)} sources responded · {len(failed)} failed · {len(ranked)} stories after dedup. "
        + tagger_caption(corpus)
    )
    with st.expander("Source check"):
        if not statuses:
            st.write("No source has reported yet.")
        for status in statuses:
            if status.ok:
                st.write(f"OK · {status.label}: {status.count} items")
            else:
                st.write(f"Failed · {status.label}: {status.error or 'unknown error'}")

    if not ranked:
        st.info("Quiet refresh — no stories came back. The source check above shows which feeds failed.")
        return

    st.subheader("Top of the list")
    st.caption("The table under these cards lists every story from this refresh.")

    for index, story in enumerate(ranked[:8]):
        with st.container(border=True):
            left, right = st.columns([5, 1])
            with left:
                title = story.headline.replace("[", "\\[").replace("]", "\\]")
                st.markdown(f"**{index + 1}. [{title}]({story.link})**")
                tickers = " ".join(story.tickers[:4]) or "no ticker"
                st.caption(
                    f"{story.publisher} · {source_label(story)} · {format_time(story.published)} · {tickers}"
                )
                st.markdown(chips_markdown(story.why))
                if story.reason:
                    st.write(story.reason)
            with right:
                st.metric("Score", f"{story.score:.2f}")
                if st.button("Story", key=f"open-{story.story_id}-{index}"):
                    open_story(story.story_id)

    st.subheader("Full ranking")
    st.caption(
        f"All {len(ranked)} stories are in this table, highest score first. "
        "Nothing was removed for being off your topics or off your watchlist."
    )

    rows = []
    for index, story in enumerate(ranked, start=1):
        rows.append(
            {
                "Rank": index,
                "Score": round(story.score, 3),
                "Headline": story.headline,
                "Tickers": " ".join(story.tickers[:4]),
                "Source": source_label(story),
                "Why": ", ".join(story.why),
                "Time": format_time(story.published),
            }
        )
    st.dataframe(rows, hide_index=True, width="stretch", height=460)

    labels = {story.story_id: f"{index}. {story.headline[:90]}" for index, story in enumerate(ranked, start=1)}
    picked = st.selectbox(
        "Open any story",
        options=list(labels),
        format_func=lambda story_id: labels[story_id],
    )
    if st.button("Open selected story"):
        open_story(picked)
