"""yfinance frames are a (field, ticker) MultiIndex. Read closes without a network call."""

from datetime import date

import pandas as pd

from newsfinder.event_study import forward_return
from newsfinder.prices import download_prices, frame_to_bars


def test_download_failure_returns_empty_bars(monkeypatch):
    import yfinance as yf

    def boom(*_args, **_kwargs):
        raise RuntimeError("yfinance down")

    monkeypatch.setattr(yf, "download", boom)
    assert download_prices(["NVDA", "SPY"]) == {"NVDA": [], "SPY": []}


def test_frame_to_bars_reads_the_multiindex():
    index = pd.to_datetime(["2026-12-03", "2026-12-04"])
    columns = pd.MultiIndex.from_tuples(
        [("Close", "NVDA"), ("Volume", "NVDA"), ("Close", "SPY"), ("Volume", "SPY")],
        names=["Price", "Ticker"],
    )
    frame = pd.DataFrame(
        [[100.0, 10.0, 50.0, 5.0], [110.0, 30.0, 51.0, 8.0]],
        index=index,
        columns=columns,
    )
    bars = frame_to_bars(frame, ["NVDA", "SPY", "MISSING"])
    assert bars["MISSING"] == []
    assert [bar.close for bar in bars["NVDA"]] == [100.0, 110.0]
    assert bars["NVDA"][1].volume == 30.0
    assert forward_return(bars["NVDA"], date(2026, 12, 4), 1) == (110 / 100) - 1
