"""Turn tags and a price reaction into one rank score.

    score = w_mag·Magnitude + w_watch·Watchlist + w_topic·Topics
          + w_react·Reaction + w_novel·Novelty

Every input story is returned. Topics and the watchlist change points.
They never remove a row. Magnitude's weight cannot drop below 0.15.
"""

from __future__ import annotations

from datetime import datetime, timezone

from newsfinder.holdings import HOLDING_SCORE, HOLDINGS
from newsfinder.market import normalize_ticker
from newsfinder.models import Components, Story
from newsfinder.prefs import UserPrefs, Weights
from newsfinder.textutil import has_term

# A 3% absolute abnormal move, or 3x average volume, fills that part of the scale.
ABNORMAL_FULL_SCALE = 0.03
VOLUME_FULL_SCALE = 3.0

# User labels land in these buckets. A custom phrase that matches none of
# them is compared as plain text against the headline.
BUCKET_KEYWORDS: dict[str, tuple[str, ...]] = {
    "plans": (
        "plan",
        "plans",
        "planning",
        "strategy",
        "capex",
        "outlook",
        "factory",
        "expand",
        "計畫",
        "計劃",
        "規劃",
        "擴產",
        "資本支出",
    ),
    "deals": (
        "deal",
        "deals",
        "merger",
        "acquisition",
        "acquire",
        "buyout",
        "stake",
        "partnership",
        "收購",
        "併購",
        "入股",
        "合併",
    ),
    "launches": (
        "launch",
        "launches",
        "unveil",
        "debut",
        "release",
        "推出",
        "發表",
        "亮相",
        "開賣",
    ),
    "ai": (
        "ai",
        "artificial intelligence",
        "gpu",
        "llm",
        "generative",
        "人工智慧",
        "生成式",
    ),
    "chips": (
        "chip",
        "chips",
        "semiconductor",
        "foundry",
        "wafer",
        "memory",
        "半導體",
        "晶片",
        "晶圓",
        "記憶體",
    ),
}

EVENT_BUCKET = {
    "plan": "plans",
    "deal": "deals",
    "launch": "launches",
}

WHY_FLOOR = 0.03


def magnitude_component(raw: float, is_official: bool) -> float:
    """Grok's surprise score, with a bump for an 8-K or a MOPS filing."""

    value = _clip(_as_float(raw))
    if is_official:
        value = _clip(max(0.55, value + 0.15))
    return value


def watchlist_component(tickers: list[str], watchlist: list[str]) -> float:
    """1 when a ticker is on the list. Partial credit for an ETF holding."""

    names = [normalize_ticker(ticker) for ticker in tickers]
    names = [name for name in names if name]
    watched = {normalize_ticker(item) for item in watchlist}
    watched.discard("")
    if not names or not watched:
        return 0.0
    held: set[str] = set()
    for item in watched:
        held.update(HOLDINGS.get(item, ()))
    best = 0.0
    for name in names:
        if name in watched:
            return 1.0
        if name in held:
            best = max(best, HOLDING_SCORE)
    return best


def topic_component(story: Story, user_topics: list[str]) -> float:
    """Share of the user's topics this story touches. A miss scores 0, not a drop."""

    if not user_topics:
        return 0.0
    found = _story_buckets(story)
    blob = f"{story.headline} {story.snippet}"
    hits = 0
    for label in user_topics:
        wanted = _buckets_for_label(label)
        if wanted & found or any(has_term(blob, item) for item in wanted):
            hits += 1
            continue
        custom = label.strip()
        if custom and has_term(blob, custom):
            hits += 1
    return hits / len(user_topics)


def reaction_component(abnormal_1d: float | None, volume_ratio: float | None) -> float:
    """Map the event-session reaction into 0..1.

    Absolute abnormal return is 70% of this part. Volume versus the 20-day
    average is 30%. If one of them is missing, the other stands alone.
    """

    parts: list[tuple[float, float]] = []
    if abnormal_1d is not None:
        parts.append((min(1.0, abs(abnormal_1d) / ABNORMAL_FULL_SCALE), 0.7))
    if volume_ratio is not None:
        stretched = (volume_ratio - 1.0) / (VOLUME_FULL_SCALE - 1.0)
        parts.append((min(1.0, max(0.0, stretched)), 0.3))
    if not parts:
        return 0.0
    weight_sum = sum(weight for _, weight in parts)
    return sum(value * weight for value, weight in parts) / weight_sum


def novelty_component(
    source_count: int,
    published: datetime | None,
    model_novelty: float | None,
    now: datetime,
) -> float:
    """First-seen headlines score higher than copies and old repeats."""

    fresh = 1.0
    count = max(1, source_count)
    if count >= 4:
        fresh = 0.35
    elif count == 3:
        fresh = 0.55
    elif count == 2:
        fresh = 0.75
    if published is not None:
        stamp = published if published.tzinfo else published.replace(tzinfo=timezone.utc)
        age_hours = (now - stamp).total_seconds() / 3600
        if age_hours >= 72:
            fresh *= 0.45
        elif age_hours >= 36:
            fresh *= 0.75
    model_value = _unit_or_none(model_novelty)
    if model_value is None:
        return _clip(fresh)
    return _clip(0.5 * fresh + 0.5 * model_value)


def score_story(story: Story, prefs: UserPrefs, now: datetime | None = None) -> Story:
    moment = now or datetime.now(timezone.utc)
    abnormal = story.study.abnormal(1) if story.study else None
    volume_ratio = story.study.volume_ratio if story.study else None
    components = Components(
        magnitude=magnitude_component(story.magnitude, story.is_official),
        watchlist=watchlist_component(story.tickers, prefs.watchlist),
        topics=topic_component(story, prefs.topics),
        reaction=reaction_component(abnormal, volume_ratio),
        novelty=novelty_component(
            len(story.source_ids),
            story.published,
            story.model_novelty,
            moment,
        ),
    )
    weights = prefs.weights.clamped()
    story.components = components
    story.score = total_score(components, weights)
    story.why = why_it_ranked(components, weights)
    return story


def rank_stories(
    stories: list[Story],
    prefs: UserPrefs,
    now: datetime | None = None,
) -> list[Story]:
    """Score every story and sort. The output length always matches the input."""

    moment = now or datetime.now(timezone.utc)
    scored = [score_story(story, prefs, moment) for story in stories]
    scored.sort(key=lambda story: (-story.score, story.headline.lower(), story.story_id))
    return scored


def total_score(components: Components, weights: Weights) -> float:
    weights = weights.clamped()
    return (
        weights.magnitude * components.magnitude
        + weights.watchlist * components.watchlist
        + weights.topics * components.topics
        + weights.reaction * components.reaction
        + weights.novelty * components.novelty
    )


def breakdown(components: Components, weights: Weights) -> list[dict]:
    weights = weights.clamped()
    rows = [
        ("Magnitude", weights.magnitude, components.magnitude),
        ("Watchlist", weights.watchlist, components.watchlist),
        ("Topics", weights.topics, components.topics),
        ("Reaction", weights.reaction, components.reaction),
        ("Novelty", weights.novelty, components.novelty),
    ]
    return [
        {
            "part": name,
            "weight": weight,
            "component": component,
            "points": weight * component,
        }
        for name, weight, component in rows
    ]


def why_it_ranked(components: Components, weights: Weights) -> list[str]:
    """Names of the parts that actually added points, largest first."""

    rows = breakdown(components, weights)
    rows.sort(key=lambda row: -row["points"])
    return [row["part"] for row in rows if row["points"] >= WHY_FLOOR][:4]


def _story_buckets(story: Story) -> set[str]:
    found: set[str] = set()
    bucket = EVENT_BUCKET.get(story.event_type)
    if bucket:
        found.add(bucket)
    blob = " ".join([story.headline, story.snippet, *story.topics])
    for name, words in BUCKET_KEYWORDS.items():
        if any(has_term(blob, word) for word in words):
            found.add(name)
    return found


def _buckets_for_label(label: str) -> set[str]:
    found = {
        name
        for name, words in BUCKET_KEYWORDS.items()
        if any(has_term(label, word) for word in words)
    }
    return found


def _as_float(value) -> float:
    try:
        if isinstance(value, bool):
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _unit_or_none(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number < 0 or number > 1:
        return None
    return number


def _clip(value: float) -> float:
    if value < 0:
        return 0.0
    if value > 1:
        return 1.0
    return value
