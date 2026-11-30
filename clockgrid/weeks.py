"""Week boundaries and duration formatting.

All timestamps are Unix epoch seconds. Weeks are computed in local time,
so a week always runs from midnight on the start day to midnight seven days
later, even across daylight-saving changes.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def week_start_for(day: date, start_weekday: int = 0) -> date:
    """Return the first day of the week containing `day`.

    `start_weekday` uses Python's convention: Monday is 0, Sunday is 6.
    """
    return day - timedelta(days=(day.weekday() - start_weekday) % 7)


def day_bounds(start: date, end: date) -> tuple[int, int]:
    """(start, end) epoch seconds from midnight on `start` to midnight on `end` (exclusive)."""
    return (
        int(datetime.combine(start, time.min).timestamp()),
        int(datetime.combine(end, time.min).timestamp()),
    )


def week_bounds(week_start: date) -> tuple[int, int]:
    """Return (start, end) epoch seconds for the week, end exclusive."""
    return day_bounds(week_start, week_start + timedelta(days=7))


def overlap_seconds(start: int, end: int, range_start: int, range_end: int) -> int:
    """Seconds of [start, end) that fall inside [range_start, range_end)."""
    return max(0, min(end, range_end) - max(start, range_start))


def format_duration(seconds: int) -> str:
    """Format as '3h 20m', '45m' or '0m'."""
    minutes = max(0, int(seconds)) // 60
    hours, minutes = divmod(minutes, 60)
    if hours and minutes:
        return f"{hours}h {minutes}m"
    if hours:
        return f"{hours}h"
    return f"{minutes}m"


def format_clock(seconds: int) -> str:
    """Format as 'H:MM:SS' for a live running timer."""
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}"


def format_date_range(first: date, last: date) -> str:
    """'Nov 23 – 29, 2026', with both days included."""
    if first.year == last.year and first.month == last.month:
        return f"{first:%b} {first.day} – {last.day}, {last.year}"
    if first.year == last.year:
        return f"{first:%b} {first.day} – {last:%b} {last.day}, {last.year}"
    return f"{first:%b} {first.day}, {first.year} – {last:%b} {last.day}, {last.year}"


def format_week_range(week_start: date) -> str:
    return format_date_range(week_start, week_start + timedelta(days=6))
