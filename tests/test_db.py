from datetime import date, timedelta

import pytest

from clockgrid.db import Database
from clockgrid.weeks import week_bounds

WEEK = date(2026, 11, 23)  # a Monday
PREV_WEEK = WEEK - timedelta(days=7)
WS, WE = week_bounds(WEEK)
HOUR = 3600


@pytest.fixture
def db():
    d = Database()
    yield d
    d.close()


def add(db, name="AI", minutes=300):
    return db.add_goal(name, "#4f8cff", minutes, period_start=WEEK)


def test_add_goal_and_order(db):
    a = add(db, "AI")
    b = add(db, "Study")
    assert [g.name for g in db.goals()] == ["AI", "Study"]
    assert a.sort_order < b.sort_order


def test_reorder_goals(db):
    a, b, c = add(db, "A"), add(db, "B"), add(db, "C")
    db.reorder_goals([c.id, a.id, b.id])
    assert [g.name for g in db.goals()] == ["C", "A", "B"]


def test_add_goal_validation(db):
    with pytest.raises(ValueError):
        db.add_goal("  ", "#000", 60, period_start=WEEK)
    with pytest.raises(ValueError):
        db.add_goal("X", "#000", 0, period_start=WEEK)


def test_starting_a_timer_stops_the_other(db):
    a, b = add(db, "AI"), add(db, "Study")
    db.start_timer(a.id, now=WS + HOUR)
    db.start_timer(b.id, now=WS + 2 * HOUR)
    running = db.running_session()
    assert running.goal_id == b.id
    progress = db.week_progress(WEEK, now=WS + 3 * HOUR)
    assert progress == {a.id: HOUR, b.id: HOUR}


def test_starting_same_timer_is_noop(db):
    a = add(db)
    s1 = db.start_timer(a.id, now=WS + 10)
    s2 = db.start_timer(a.id, now=WS + 20)
    assert s1.id == s2.id


def test_stop_timer(db):
    a = add(db)
    db.start_timer(a.id, now=WS + HOUR)
    stopped = db.stop_timer(now=WS + 2 * HOUR)
    assert stopped.end_ts == WS + 2 * HOUR
    assert db.running_session() is None
    assert db.stop_timer() is None


def test_very_short_sessions_are_discarded(db):
    a, b = add(db, "AI"), add(db, "Study")
    db.start_timer(a.id, now=WS)
    db.start_timer(b.id, now=WS + 10)  # switching after 10s drops the AI session
    assert db.stop_timer(now=WS + 40) is None
    assert db.sessions_between(WS, WE, now=WE) == []


def test_running_session_counts_up_to_now(db):
    a = add(db)
    db.start_timer(a.id, now=WS + HOUR)
    assert db.week_progress(WEEK, now=WS + HOUR + 1800) == {a.id: 1800}


def test_sessions_crossing_week_boundary_are_clipped(db):
    a = add(db)
    db.add_session(a.id, WS - HOUR, WS + HOUR)  # starts in the previous week
    db.add_session(a.id, WE - HOUR, WE + 5 * HOUR)  # ends in the next week
    assert db.week_progress(WEEK, now=WE + 10 * HOUR) == {a.id: 2 * HOUR}


def test_add_session_validation(db):
    a = add(db)
    with pytest.raises(ValueError):
        db.add_session(a.id, WS + HOUR, WS + HOUR)


def test_changing_target_keeps_past_weeks(db):
    a = add(db, minutes=300)
    db.snapshot_week(PREV_WEEK)
    db.update_goal(a.id, name="AI", color="#fff", target_minutes=600, period_start=WEEK)
    assert db.target_for_period(a.id, PREV_WEEK) == 300
    assert db.target_for_period(a.id, WEEK) == 600
    # a later week the app was never opened in uses the latest known target
    assert db.target_for_period(a.id, WEEK + timedelta(days=21)) == 600


def test_archiving_stops_its_running_timer(db):
    a = add(db)
    db.start_timer(a.id, now=WS)
    db.set_archived(a.id, True, now=WS + HOUR)
    assert db.running_session() is None
    assert db.goals() == []
    assert len(db.goals(include_archived=True)) == 1


def test_delete_goal_removes_sessions(db):
    a = add(db)
    db.add_session(a.id, WS, WS + HOUR)
    db.delete_goal(a.id)
    assert db.goal(a.id) is None
    assert db.sessions_between(WS, WE, now=WE) == []


def test_week_start_setting(db):
    assert db.week_start_day == 0
    db.week_start_day = 6
    assert db.current_week_start(date(2026, 11, 27)) == date(2026, 11, 22)
    with pytest.raises(ValueError):
        db.week_start_day = 7


# ---------------------------------------------------------------- count goals


def add_count(db, name="LeetCode", target=6, unit="problems"):
    return db.add_goal(name, "#f2994a", target, kind="count", unit=unit, period_start=WEEK)


def test_count_goal_fields(db):
    g = add_count(db)
    assert g.is_count and g.unit == "problems" and g.target_minutes == 6
    t = add(db, "AI")
    assert not t.is_count and t.unit == ""


def test_tallies_count_towards_their_week(db):
    g = add_count(db)
    db.add_tally(g.id, now=WS + HOUR)
    db.add_tally(g.id, amount=2, now=WS + 2 * HOUR)
    db.add_tally(g.id, now=WE + HOUR)  # next week
    db.add_tally(g.id, now=WS - HOUR)  # previous week
    assert db.week_progress(WEEK, now=WE) == {g.id: 3}


def test_time_and_count_progress_together(db):
    t, c = add(db, "AI"), add_count(db)
    db.add_session(t.id, WS, WS + HOUR)
    db.add_tally(c.id, now=WS + 10)
    assert db.week_progress(WEEK, now=WE) == {t.id: HOUR, c.id: 1}


def test_undo_tally_removes_latest_in_week(db):
    g = add_count(db)
    db.add_tally(g.id, now=WS + 10)
    db.add_tally(g.id, amount=2, now=WS + 20)
    assert db.undo_tally(g.id, WEEK, WEEK + timedelta(days=7)) is True
    assert db.week_progress(WEEK, now=WE) == {g.id: 1}
    assert db.undo_tally(g.id, WEEK, WEEK + timedelta(days=7)) is True
    assert db.undo_tally(g.id, WEEK, WEEK + timedelta(days=7)) is False


def test_first_activity_includes_tallies(db):
    g = add_count(db)
    db.add_tally(g.id, now=WS + 500)
    db.add_tally(g.id, now=WS + 100)
    assert db.first_activity_ts(g.id) == WS + 100


def test_update_goal_changes_unit_only_for_count_goals(db):
    c, t = add_count(db), add(db, "AI")
    db.update_goal(c.id, name="LC", color="#000", target_minutes=8, unit="katas", period_start=WEEK)
    db.update_goal(t.id, name="AI", color="#000", target_minutes=60, unit="katas", period_start=WEEK)
    assert db.goal(c.id).unit == "katas" and db.goal(c.id).target_minutes == 8
    assert db.goal(t.id).unit == ""


def test_unknown_kind_rejected(db):
    with pytest.raises(ValueError):
        db.add_goal("X", "#000", 1, kind="distance", period_start=WEEK)


def test_old_database_is_upgraded(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(
        "CREATE TABLE goals (id INTEGER PRIMARY KEY, name TEXT NOT NULL, color TEXT NOT NULL,"
        " target_minutes INTEGER NOT NULL, archived INTEGER NOT NULL DEFAULT 0,"
        " sort_order INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL);"
        "INSERT INTO goals (name, color, target_minutes, created_at) VALUES ('AI', '#fff', 300, 0);"
    )
    old.commit()
    old.close()
    d = Database(path)
    (g,) = d.goals()
    assert g.name == "AI" and g.kind == "time" and not g.is_count
    d.add_tally(add_count(d).id, now=WS)  # new table exists
    d.close()


def test_format_amount():
    from clockgrid.db import Goal, format_amount

    count = Goal(1, "LC", "#000", 6, False, 0, kind="count", unit="problems")
    timed = Goal(2, "AI", "#000", 60, False, 0)
    assert format_amount(count, 4) == "4 problems"
    assert format_amount(timed, 3 * HOUR + 20 * 60) == "3h 20m"


# -------------------------------------------------------------- periods


def test_goal_period_fields_and_default(db):
    weekly = add(db, "AI")
    daily = db.add_goal("Anki", "#000", 20, period_unit="day")
    assert (weekly.period_unit, weekly.period_count, weekly.period_text) == ("week", 1, "Weekly")
    assert (daily.period_unit, daily.period_text) == ("day", "Daily")


def test_invalid_period_rejected(db):
    with pytest.raises(ValueError):
        db.add_goal("X", "#000", 1, period_unit="year")
    with pytest.raises(ValueError):
        db.add_goal("X", "#000", 1, period_count=0)


def test_target_recorded_for_the_goals_own_period(db):
    g = db.add_goal("Reading", "#000", 600, period_unit="month")
    start = db.period_start_for(g)
    assert start.day == 1
    assert db.target_for_period(g.id, start) == 600
    db.update_goal(g.id, name="Reading", color="#000", target_minutes=900)
    assert db.target_for_period(g.id, start) == 900


def test_snapshot_current_uses_each_goals_period(db):
    from datetime import date as d

    monthly = db.add_goal("M", "#000", 60, period_unit="month", period_start=d(2026, 10, 1))
    daily = db.add_goal("D", "#000", 60, period_unit="day", period_start=d(2026, 10, 1))
    db.snapshot_current(today=d(2026, 11, 18))
    assert db.snapshot_range(monthly.id) == (d(2026, 10, 1), d(2026, 11, 1))
    assert db.snapshot_range(daily.id) == (d(2026, 10, 1), d(2026, 11, 18))


def test_progress_between(db):
    g = add(db)
    db.add_session(g.id, WS, WS + 2 * HOUR)
    assert db.progress_between(WS + HOUR, WS + 10 * HOUR, now=WE) == {g.id: HOUR}


def test_old_database_gets_period_columns(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(
        "CREATE TABLE goals (id INTEGER PRIMARY KEY, name TEXT NOT NULL, color TEXT NOT NULL,"
        " target_minutes INTEGER NOT NULL, archived INTEGER NOT NULL DEFAULT 0,"
        " sort_order INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL,"
        " kind TEXT NOT NULL DEFAULT 'time', unit TEXT NOT NULL DEFAULT '');"
        "INSERT INTO goals (name, color, target_minutes, created_at) VALUES ('AI', '#fff', 300, 0);"
    )
    old.commit()
    old.close()
    d = Database(path)
    (g,) = d.goals()
    assert (g.period_unit, g.period_count) == ("week", 1)
    d.close()


# ------------------------------------------------------- pause and resume


def test_pause_and_resume_excludes_the_break(db):
    a = add(db)
    db.start_timer(a.id, now=WS)
    db.pause_timer(now=WS + 40 * 60)
    state = db.timers(WS + HOUR)[a.id]
    assert (state.running, state.elapsed) == (False, 40 * 60)
    db.start_timer(a.id, now=WS + HOUR)
    state = db.timers(WS + HOUR + 60)[a.id]
    assert (state.running, state.elapsed) == (True, 41 * 60)
    db.stop_timer(now=WS + HOUR + 20 * 60)
    assert db.timers(WS + 2 * HOUR) == {}
    assert db.week_progress(WEEK, now=WE) == {a.id: HOUR}


def test_switching_pauses_the_other_timer(db):
    a, b = add(db, "Work"), add(db, "Break")
    db.start_timer(a.id, now=WS)
    db.start_timer(b.id, now=WS + 40 * 60)
    db.start_timer(a.id, now=WS + HOUR)  # back after 20 minutes
    timers = db.timers(WS + HOUR + 5 * 60)
    assert (timers[a.id].running, timers[a.id].elapsed) == (True, 45 * 60)
    assert (timers[b.id].running, timers[b.id].elapsed) == (False, 20 * 60)


def test_stop_a_paused_timer_keeps_its_time(db):
    a = add(db)
    db.start_timer(a.id, now=WS)
    db.pause_timer(now=WS + HOUR)
    db.stop_timer(now=WS + 2 * HOUR, goal_id=a.id)
    assert db.timers(WS + 2 * HOUR) == {}
    assert db.week_progress(WEEK, now=WE) == {a.id: HOUR}


def test_short_pieces_of_a_longer_timer_are_kept(db):
    a = add(db)
    for i in range(3):  # three 30-second pieces
        db.start_timer(a.id, now=WS + i * 100)
        db.pause_timer(now=WS + i * 100 + 30)
    db.stop_timer(now=WS + 400, goal_id=a.id)
    assert db.week_progress(WEEK, now=WE) == {a.id: 90}


def test_short_paused_timer_is_discarded_on_stop(db):
    a = add(db)
    db.start_timer(a.id, now=WS)
    db.pause_timer(now=WS + 20)
    assert db.stop_timer(now=WS + 60, goal_id=a.id) is None
    assert db.sessions_between(WS, WE, now=WE) == []


def test_timer_left_paused_counts_as_stopped(db):
    a = add(db)
    db.start_timer(a.id, now=WS)
    db.pause_timer(now=WS + HOUR)
    assert db.timers(WS + 20 * HOUR) == {}
    db.start_timer(a.id, now=WS + 20 * HOUR)
    assert db.timers(WS + 21 * HOUR)[a.id].elapsed == HOUR  # a fresh timer
    assert db.week_progress(WEEK, now=WS + 21 * HOUR) == {a.id: 2 * HOUR}


def test_paused_timer_survives_reopening(tmp_path):
    d = Database(tmp_path / "t.db")
    a = add(d)
    d.start_timer(a.id, now=WS)
    d.pause_timer(now=WS + HOUR)
    d.close()
    d = Database(tmp_path / "t.db")
    assert d.timers(WS + 2 * HOUR)[a.id].elapsed == HOUR
    d.delete_goal(a.id)
    assert d.timers(WS + 2 * HOUR) == {}
    d.close()


def test_timer_running_before_an_upgrade_is_recognised(db):
    a = add(db)  # older versions stored only the open session
    db.conn.execute("INSERT INTO sessions (goal_id, start_ts) VALUES (?, ?)", (a.id, WS))
    assert db.timers(WS + HOUR)[a.id].elapsed == HOUR
    db.pause_timer(now=WS + HOUR)
    assert db.timers(WS + 2 * HOUR)[a.id].elapsed == HOUR
