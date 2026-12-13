"""Daily bars from yfinance, shaped so the rest of the app can ignore pandas.

Benchmarks are always requested: SPY for the US, 0050.TW for Taiwan.
If the download fails, every symbol comes back empty and Reaction stays 0.
"""

from __future__ import annotations

from collections import Counter
from datetime import date

import pandas as pd

from newsfinder.isolate import isolate
from newsfinder.market import normalize_ticker, yahoo_symbol
from newsfinder.models import Bar, Story

PRICE_TICKER_LIMIT = 24
_DOWNLOAD_FAILED = object()


def tickers_for_prices(stories: list[Story], watchlist: list[str]) -> list[str]:
    symbols = ["SPY", "0050.TW"]

    def add(ticker: str) -> None:
        symbol = yahoo_symbol(ticker)
        if symbol and symbol not in symbols:
            symbols.append(symbol)

    for item in watchlist:
        add(item)
    counts: Counter[str] = Counter()
    for story in stories:
        for ticker in story.tickers:
            normalized = normalize_ticker(ticker)
            if normalized:
                counts[normalized] += 1
    for ticker, _count in counts.most_common():
        add(ticker)
        if len(symbols) >= PRICE_TICKER_LIMIT + 2:
            break
    return symbols


def download_prices(symbols: list[str]) -> dict[str, list[Bar]]:
    if not symbols:
        return {}
    empty = {symbol: [] for symbol in symbols}

    def _download():
        import logging

        import yfinance as yf

        logging.getLogger("yfinance").setLevel(logging.ERROR)
        return yf.download(
            list(symbols),
            period="6mo",
            interval="1d",
            auto_adjust=True,
            progress=False,
            threads=False,
            group_by="column",
        )

    frame = isolate("download_prices", _download, _DOWNLOAD_FAILED)
    if frame is _DOWNLOAD_FAILED:
        return empty
    return frame_to_bars(frame, symbols)


def frame_to_bars(frame, symbols: list[str]) -> dict[str, list[Bar]]:
    """Read a yfinance frame. Columns are a (field, ticker) MultiIndex."""

    empty = {symbol: [] for symbol in symbols}
    if frame is None or len(getattr(frame, "index", [])) == 0:
        return empty
    columns = getattr(frame, "columns", None)
    if not isinstance(columns, pd.MultiIndex):
        return empty
    available: dict[str, dict[str, tuple]] = {}
    for field, ticker in columns:
        available.setdefault(str(ticker).upper(), {})[str(field).lower()] = (field, ticker)
    for symbol in symbols:
        fields = available.get(symbol.upper())
        if not fields or "close" not in fields:
            continue
        close = frame[fields["close"]]
        volume = frame[fields["volume"]] if "volume" in fields else None
        by_day: dict[date, Bar] = {}
        for stamp, raw_close in close.items():
            if not _is_number(raw_close):
                continue
            session = stamp.date() if hasattr(stamp, "date") else stamp
            raw_volume = None
            if volume is not None:
                candidate = volume.loc[stamp]
                if _is_number(candidate):
                    raw_volume = float(candidate)
            by_day[session] = Bar(session, float(raw_close), raw_volume)
        empty[symbol] = [by_day[day] for day in sorted(by_day)]
    return empty


def bars_to_payload(prices: dict[str, list[Bar]]) -> dict:
    return {
        symbol: [
            [bar.session.isoformat(), bar.close, bar.volume]
            for bar in bars
        ]
        for symbol, bars in prices.items()
    }


def bars_from_payload(payload: dict | None) -> dict[str, list[Bar]]:
    parsed: dict[str, list[Bar]] = {}
    for symbol, rows in (payload or {}).items():
        bars: list[Bar] = []
        for row in rows or []:
            volume = None if row[2] is None else float(row[2])
            bars.append(Bar(date.fromisoformat(row[0]), float(row[1]), volume))
        parsed[str(symbol)] = bars
    return parsed


def _is_number(value) -> bool:
    try:
        if value is None or pd.isna(value):
            return False
        float(value)
    except (TypeError, ValueError):
        return False
    return True
