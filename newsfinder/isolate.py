"""The fail-soft boundary.

One failed step must not take the page down. Call sites go through
``isolate()`` instead of copying ``except Exception``. This module is the
only place that catch is allowed.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


def isolate(
    step: str,
    call: Callable[[], T],
    fallback: T,
    on_error: Callable[[str, Exception], None] | None = None,
) -> T:
    """Run *call*. On any exception, return *fallback* and do not raise."""

    try:
        return call()
    except Exception as exc:
        if on_error is not None:
            on_error(step, exc)
        return fallback
