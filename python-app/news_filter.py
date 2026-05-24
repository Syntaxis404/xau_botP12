"""
news_filter.py
──────────────
Economic calendar news filter.

Fetches the ForexFactory weekly calendar and checks whether any
high-impact USD event falls within the trading pause window defined
in config.py (NEWS_WINDOW_MINUTES before or after the event).

Usage:
    from news_filter import check_news_filter

    blocked, event_name, minutes_away = check_news_filter()
    if blocked:
        print(f"Trading paused — {event_name} in ~{minutes_away} min")
"""

import requests
from datetime import datetime, timezone, timedelta
from config import (
    CALENDAR_URL,
    ET_ZONE,
    HIGH_IMPACT_KEYWORDS,
    NEWS_WINDOW_MINUTES,
)


def fetch_news_events() -> list:
    """
    Download this week's economic calendar from ForexFactory.

    Returns:
        List of event dicts, or an empty list on failure.
    """
    try:
        resp = requests.get(CALENDAR_URL, timeout=10)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        print(f"Could not fetch news calendar: {e}")
        return []


def is_high_impact_usd(event: dict) -> bool:
    """
    Return True if the event is a high-impact USD event matching
    one of the keywords in HIGH_IMPACT_KEYWORDS.
    """
    if event.get("country", "").upper() != "USD":
        return False
    if event.get("impact", "").lower() != "high":
        return False
    title = event.get("title", "")
    return any(kw.lower() in title.lower() for kw in HIGH_IMPACT_KEYWORDS)


def parse_event_time(event: dict):
    """
    Convert a ForexFactory event date + time string (Eastern Time)
    to a UTC-aware datetime.

    ForexFactory format: date="01-15-2026", time="8:30am"

    Returns:
        UTC datetime, or None if the time cannot be parsed.
    """
    date_str = event.get("date", "")
    time_str = event.get("time", "").strip()

    if not date_str or not time_str:
        return None
    if time_str.lower() in ("all day", "tentative", ""):
        return None

    try:
        dt_et = ET_ZONE.localize(
            datetime.strptime(f"{date_str} {time_str}", "%m-%d-%Y %I:%M%p")
        )
        return dt_et.astimezone(timezone.utc)
    except Exception:
        return None


def check_news_filter() -> tuple:
    """
    Check whether a high-impact USD news event is within
    NEWS_WINDOW_MINUTES of the current time.

    Returns:
        (is_blocked: bool, event_name: str | None, minutes_away: int | None)
    """
    events  = fetch_news_events()
    now_utc = datetime.now(timezone.utc)
    window  = timedelta(minutes=NEWS_WINDOW_MINUTES)

    for event in events:
        if not is_high_impact_usd(event):
            continue

        event_time = parse_event_time(event)
        if event_time is None:
            continue

        diff = abs(now_utc - event_time)
        if diff <= window:
            minutes_away = int(diff.total_seconds() / 60)
            return True, event.get("title", "Unknown Event"), minutes_away

    return False, None, None
