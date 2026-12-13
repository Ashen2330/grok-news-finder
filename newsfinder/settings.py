"""Where the API key and the SEC contact email come from.

Order: environment variable, then Streamlit secrets, then a default.
The key is never written into a story, the digest, or the repo.
"""

from __future__ import annotations

import os

from newsfinder.isolate import isolate

DEFAULT_MODEL = "grok-4.7"
DEFAULT_CONTACT = "student@example.com"


def load_settings() -> dict[str, str]:
    api_key = os.environ.get("XAI_API_KEY", "").strip()
    model = os.environ.get("XAI_MODEL", "").strip()
    contact = os.environ.get("SEC_CONTACT_EMAIL", "").strip()
    if not (api_key and model and contact):
        secret_key, secret_model, secret_contact = _streamlit_secrets()
        api_key = api_key or secret_key
        model = model or secret_model
        contact = contact or secret_contact
    return {
        "api_key": api_key,
        "model": model or DEFAULT_MODEL,
        "sec_contact_email": contact or DEFAULT_CONTACT,
    }


def _streamlit_secrets() -> tuple[str, str, str]:
    def _read() -> tuple[str, str, str]:
        import streamlit as st

        secrets = st.secrets
        return (
            str(secrets.get("XAI_API_KEY", "") or "").strip(),
            str(secrets.get("XAI_MODEL", "") or "").strip(),
            str(secrets.get("SEC_CONTACT_EMAIL", "") or "").strip(),
        )

    return isolate("streamlit secrets", _read, ("", "", ""))
