"""Reduced copy of the pre-fix fail-soft pattern.

Production code must not look like this. ``newsfinder/isolate.py`` is the
only module allowed to catch ``Exception``. CI runs ruff on this file and
must report BLE001, including on the line that tries to hide behind noqa.
"""


def swallow_raw(call):
    try:
        return call()
    except Exception:
        return None


def swallow_noqa(call):
    try:
        return call()
    except Exception:  # noqa: BLE001
        return None
