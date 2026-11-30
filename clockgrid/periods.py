"""Goal periods: how often a goal's target resets.

A period is a unit (day, week or month) and a count, so "daily" is
(day, 1), "monthly" is (month, 1) and "every 2 weeks" is (week, 2).

Periods are calendar-aligned: days start at midnight, weeks on the
configured first day of the week, months on the 1st. Multi-unit periods
("every 3 days") count from an anchor date, the day the goal was created.
"""

from __future__ import annotations

from datetime import date, timedelta

from clockgrid.weeks import format_date_range, format_week_range, week_start_for

DAY = "day"
WEEK = "week"
MONTH = "month"
UNITS = (DAY, WEEK, MONTH)

_APPROX_DAYS = {DAY: 1.0, WEEK: 7.0, MONTH: 30.44}


def _month_index(d: date) -> int:
    return d.year * 12 + d.month - 1


def _month_start(index: int) -> date:
    return date(index // 12, index % 12 + 1, 1)


def period_start(unit: str, count: int, day: date, anchor: date, week_start_day: int = 0) -> date:
    """First day of the period that contains `day`."""
    if unit == DAY:
        return anchor + timedelta(days=(day - anchor).days // count * count)
    if unit == WEEK:
        first = week_start_for(anchor, week_start_day)
        weeks = (week_start_for(day, week_start_day) - first).days // 7
        return first + timedelta(weeks=weeks // count * count)
    if unit == MONTH:
        first = _month_index(anchor)
        return _month_start(first + (_month_index(day) - first) // count * count)
    raise ValueError(f"Unknown period unit: {unit}")


def next_period_start(unit: str, count: int, start: date) -> date:
    """First day of the period after the one starting on `start`."""
    if unit == DAY:
        return start + timedelta(days=count)
    if unit == WEEK:
        return start + timedelta(weeks=count)
    if unit == MONTH:
        return _month_start(_month_index(start) + count)
    raise ValueError(f"Unknown period unit: {unit}")


def describe(unit: str, count: int) -> str:
    """'Daily', 'Weekly', 'Monthly' or 'Every 2 weeks'."""
    if count == 1:
        return {DAY: "Daily", WEEK: "Weekly", MONTH: "Monthly"}[unit]
    return f"Every {count} {unit}s"


def per(unit: str, count: int) -> str:
    """'a day', 'a week', 'a month' or 'every 2 weeks', as in '6 problems a week'."""
    return f"a {unit}" if count == 1 else f"every {count} {unit}s"


def noun(unit: str, count: int, n: int) -> str:
    """'week'/'weeks' (or 'period'/'periods' for custom lengths), to go after a number."""
    base = unit if count == 1 else "period"
    return base if n == 1 else base + "s"


def approx_days(unit: str, count: int) -> float:
    return _APPROX_DAYS[unit] * count


def format_period(unit: str, count: int, start: date, end: date) -> str:
    """Human-readable period, `end` exclusive: 'Mon 30 Nov 2026', 'Nov 23 – 29, 2026', 'November 2026'."""
    if count == 1 and unit == DAY:
        return f"{start:%a} {start.day} {start:%b %Y}"
    if count == 1 and unit == WEEK:
        return format_week_range(start)
    if count == 1 and unit == MONTH:
        return f"{start:%B %Y}"
    return format_date_range(start, end - timedelta(days=1))


def short_label(unit: str, start: date) -> str:
    """Compact axis label: 'Nov 23', or 'Nov' / "Jan '27" for months."""
    if unit == MONTH:
        return f"{start:%b}" if start.month != 1 else f"{start:%b} '{start:%y}"
    return f"{start:%b} {start.day}"


def time_left(end_ts: int, now: int) -> str:
    """'3 days left', '1 day left', '5h left' or '<1h left'."""
    seconds = max(0, end_ts - now)
    days = seconds // 86400
    if days >= 2:
        return f"{days} days left"
    if days == 1:
        return "1 day left"
    hours = seconds // 3600
    return f"{hours}h left" if hours else "<1h left"
