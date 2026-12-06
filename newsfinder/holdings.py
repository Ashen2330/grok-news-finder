"""Static top holdings for the default ETFs.

Snapshot date: 2026-12-04, from the managers' public holding pages.
0050 is 元大台灣50. 0052 is 富邦科技 (a tech ETF, not the mid-cap fund).
This is the top of each book, not every constituent. A later version can
refresh it. Until then the list is intentional and easy to read.

News about one of these names gets a partial watchlist boost when the
visitor watches the ETF. It does not get hidden when they don't.
"""

from __future__ import annotations

# Ticker -> weight percent, heaviest first. The weight is only documentation.
HOLDINGS_0050: dict[str, float] = {
    "2330": 59.57,
    "2454": 6.12,
    "2317": 2.94,
    "2308": 2.50,
    "3711": 2.07,
    "1303": 1.40,
    "2383": 1.40,
    "2891": 1.21,
    "2881": 1.17,
    "2303": 1.15,
    "3037": 1.12,
    "2882": 0.99,
    "3017": 0.99,
    "2345": 0.85,
    "2887": 0.85,
    "2885": 0.79,
    "2382": 0.77,
    "2884": 0.69,
    "2412": 0.66,
    "2327": 0.65,
}

HOLDINGS_0052: dict[str, float] = {
    "2330": 66.79,
    "2454": 6.87,
    "2317": 3.30,
    "3711": 2.33,
    "2383": 1.57,
    "2303": 1.29,
    "3037": 1.26,
    "3017": 1.11,
    "2382": 0.86,
    "2327": 0.73,
    "3443": 0.66,
    "2357": 0.65,
    "3231": 0.60,
    "6669": 0.58,
    "2408": 0.56,
    "3653": 0.54,
    "2301": 0.52,
    "3008": 0.50,
    "2344": 0.44,
    "3661": 0.43,
}

HOLDINGS: dict[str, tuple[str, ...]] = {
    "0050": tuple(HOLDINGS_0050),
    "0052": tuple(HOLDINGS_0052),
}

# Partial credit when the story is about a holding rather than the ETF itself.
HOLDING_SCORE = 0.70
