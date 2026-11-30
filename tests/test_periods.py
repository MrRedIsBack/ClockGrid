from datetime import date

import pytest

from clockgrid import periods
from clockgrid.periods import DAY, MONTH, WEEK

ANCHOR = date(2026, 11, 4)  # a Wednesday


@pytest.mark.parametrize(
    "unit, count, day, expected",
    [
        (DAY, 1, date(2026, 11, 30), date(2026, 11, 30)),
        (DAY, 3, date(2026, 11, 4), date(2026, 11, 4)),
        (DAY, 3, date(2026, 11, 6), date(2026, 11, 4)),
        (DAY, 3, date(2026, 11, 7), date(2026, 11, 7)),
        (DAY, 3, date(2026, 11, 3), date(2026, 11, 1)),  # before the anchor
        (WEEK, 1, date(2026, 11, 30), date(2026, 11, 30)),  # Monday
        (WEEK, 1, date(2026, 11, 29), date(2026, 11, 23)),  # Sunday
        (WEEK, 2, date(2026, 11, 2), date(2026, 11, 2)),  # anchor's week starts Nov 2
        (WEEK, 2, date(2026, 11, 15), date(2026, 11, 2)),
        (WEEK, 2, date(2026, 11, 16), date(2026, 11, 16)),
        (MONTH, 1, date(2026, 11, 30), date(2026, 11, 1)),
        (MONTH, 3, date(2026, 12, 31), date(2026, 11, 1)),
        (MONTH, 3, date(2027, 2, 1), date(2027, 2, 1)),
        (MONTH, 2, date(2026, 10, 9), date(2026, 9, 1)),  # before the anchor
    ],
)
def test_period_start(unit, count, day, expected):
    assert periods.period_start(unit, count, day, ANCHOR) == expected


def test_week_periods_follow_the_week_start_setting():
    assert periods.period_start(WEEK, 1, date(2026, 11, 30), ANCHOR, week_start_day=6) == date(2026, 11, 29)


def test_next_period_start():
    assert periods.next_period_start(DAY, 1, date(2026, 11, 30)) == date(2026, 12, 1)
    assert periods.next_period_start(WEEK, 2, date(2026, 11, 2)) == date(2026, 11, 16)
    assert periods.next_period_start(MONTH, 1, date(2026, 12, 1)) == date(2027, 1, 1)
    assert periods.next_period_start(MONTH, 3, date(2026, 11, 1)) == date(2027, 2, 1)


def test_describe_and_nouns():
    assert periods.describe(DAY, 1) == "Daily"
    assert periods.describe(MONTH, 1) == "Monthly"
    assert periods.describe(WEEK, 2) == "Every 2 weeks"
    assert periods.per(WEEK, 1) == "a week"
    assert periods.per(DAY, 3) == "every 3 days"
    assert periods.noun(DAY, 1, 1) == "day"
    assert periods.noun(MONTH, 1, 4) == "months"
    assert periods.noun(WEEK, 2, 3) == "periods"


def test_format_period():
    assert periods.format_period(DAY, 1, date(2026, 11, 30), date(2026, 12, 1)) == "Mon 30 Nov 2026"
    assert periods.format_period(WEEK, 1, date(2026, 11, 23), date(2026, 11, 30)) == "Nov 23 – 29, 2026"
    assert periods.format_period(MONTH, 1, date(2026, 11, 1), date(2026, 12, 1)) == "November 2026"
    assert periods.format_period(WEEK, 2, date(2026, 11, 2), date(2026, 11, 16)) == "Nov 2 – 15, 2026"


def test_time_left():
    assert periods.time_left(1000 + 3 * 86400 + 5, 1000) == "3 days left"
    assert periods.time_left(1000 + 86400 + 5, 1000) == "1 day left"
    assert periods.time_left(1000 + 5 * 3600 + 5, 1000) == "5h left"
    assert periods.time_left(1000 + 600, 1000) == "<1h left"
