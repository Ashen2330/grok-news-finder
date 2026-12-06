"""App entry point. The sidebar stays up; the menu switches the four screens."""

import streamlit as st

from newsfinder.screens.about import page as about_page
from newsfinder.screens.feed import page as feed_page
from newsfinder.screens.settings import page as settings_page
from newsfinder.screens.story import page as story_page
from newsfinder.ui import register_story_page, render_sidebar

st.set_page_config(page_title="Grok News Finder", page_icon="📰", layout="wide")

render_sidebar()

story = st.Page(story_page, title="Story", icon="📈", url_path="story")
register_story_page(story)

navigation = st.navigation(
    [
        st.Page(feed_page, title="Feed", icon="📰", default=True),
        story,
        st.Page(settings_page, title="Settings", icon="⚙️", url_path="settings"),
        st.Page(about_page, title="About", icon="ℹ️", url_path="about"),
    ]
)
navigation.run()
