"""History and statistics derived from sessions, tallies and target snapshots.

Every goal is judged per period: a day, a week, a month, or a custom length
(see clockgrid.periods). Only finished periods count towards hit rates and
averages; the current period is reported separately as "in progress" so a
half-done period never reads as a miss.
"""

from __future__ import annotations

import html
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from clockgrid.db import Database, Goal, target_in_base_units
from clockgrid.weeks import WEEKDAY_NAMES, day_bounds, format_duration

EVEN_LAST_TWO_DAYS = 2 / 7  # share of time the last two days would get if spread evenly


@dataclass(frozen=True)
class PeriodResult:
    """One goal's period. `worked` and `target` are in the goal's base unit:
    seconds for a time goal, items for a count goal."""

    start: date
    end: date  # first day after the period
    worked: int
    target: int
    complete: bool  # False for the period still in progress

    @property
    def completion(self) -> float:
        return self.worked / self.target if self.target else 0.0

    @property
    def hit(self) -> bool:
        return self.target > 0 and self.worked >= self.target


@dataclass(frozen=True)
class Summary:
    periods_completed: int
    periods_hit: int
    avg_completion: float | None
    current_streak: int
    best_streak: int
    total_worked: int

    @property
    def hit_rate(self) -> float | None:
        return self.periods_hit / self.periods_completed if self.periods_completed else None


# ---------------------------------------------------------- period results


def tracked_periods(db: Database, goal: Goal, today: date) -> list[date]:
    """Start days of the periods a goal was tracked in, oldest first.

    Starts at the earliest of: its first target snapshot, its creation, or
    its first session or tally. Ends at the current period, or for an
    archived goal at the last period it had a target.
    """
    snapshots = db.snapshot_range(goal.id)
    candidates = [goal.anchor] if goal.created_at else []
    if snapshots:
        candidates.append(snapshots[0])
    first_ts = db.first_activity_ts(goal.id)
    if first_ts is not None:
        candidates.append(date.fromtimestamp(first_ts))
    if not candidates:
        return []
    start = db.period_start_for(goal, min(candidates))

    last = db.period_start_for(goal, today)
    if goal.archived and snapshots:
        last = min(last, db.period_start_for(goal, snapshots[1]))

    starts = []
    while start <= last:
        starts.append(start)
        start = db.period_end_for(goal, start)
    return starts


def period_results(
    db: Database, goals: list[Goal], today: date, now: int
) -> dict[int, list[PeriodResult]]:
    """Per-goal results for every period the goal was tracked in, oldest first."""
    progress_cache: dict[tuple[date, date], dict[int, int]] = {}
    out: dict[int, list[PeriodResult]] = {}
    for goal in goals:
        results = []
        for start in tracked_periods(db, goal, today):
            end = db.period_end_for(goal, start)
            if (start, end) not in progress_cache:
                progress_cache[(start, end)] = db.progress_between(*day_bounds(start, end), now)
            results.append(
                PeriodResult(
                    start=start,
                    end=end,
                    worked=progress_cache[(start, end)].get(goal.id, 0),
                    target=target_in_base_units(goal, db.target_for_period(goal.id, start)),
                    complete=end <= today,
                )
            )
        out[goal.id] = results
    return out


def since(results: list[PeriodResult], first_day: date | None) -> list[PeriodResult]:
    """Results for periods that overlap `first_day` or later."""
    if first_day is None:
        return list(results)
    return [r for r in results if r.end > first_day]


def combine(results_by_goal: dict[int, list[PeriodResult]]) -> list[PeriodResult]:
    """Sum goals into one result per period (worked vs total target).

    Only meaningful for goals that share a unit and a period, e.g. weekly
    time goals.
    """
    by_period: dict[tuple[date, date], list[PeriodResult]] = {}
    for results in results_by_goal.values():
        for r in results:
            by_period.setdefault((r.start, r.end), []).append(r)
    return [
        PeriodResult(
            start=start,
            end=end,
            worked=sum(r.worked for r in rs),
            target=sum(r.target for r in rs),
            complete=all(r.complete for r in rs),
        )
        for (start, end), rs in sorted(by_period.items())
    ]


@dataclass(frozen=True)
class Trend:
    recent: float  # average completion over each goal's latest finished periods
    before: float  # ... and over the same number of periods before those


def trend(results_by_goal: dict[int, list[PeriodResult]]) -> Trend | None:
    """Is completion going up or down? Compares each goal's latest finished
    periods with the ones before, then averages across goals, so daily,
    weekly and monthly goals all count equally."""
    recents, befores = [], []
    for results in results_by_goal.values():
        done = [r for r in results if r.complete]
        if len(done) < 4:
            continue
        n = min(4, len(done) // 2)
        recents.append(sum(r.completion for r in done[-n:]) / n)
        befores.append(sum(r.completion for r in done[-2 * n : -n]) / n)
    if not recents:
        return None
    return Trend(sum(recents) / len(recents), sum(befores) / len(befores))


# ---------------------------------------------------------------- summary


def streaks(hits: list[bool], in_progress_hit: bool = False) -> tuple[int, int]:
    """(current, best) run of consecutive hits over finished periods.

    A period still in progress that is already hit extends the current
    streak; one that isn't hit yet doesn't break it.
    """
    best = run = 0
    for hit in hits:
        run = run + 1 if hit else 0
        best = max(best, run)
    if in_progress_hit:
        run += 1
        best = max(best, run)
    return run, best


def summarize(results: list[PeriodResult]) -> Summary:
    done = [r for r in results if r.complete]
    live = [r for r in results if not r.complete]
    current, best = streaks([r.hit for r in done], bool(live) and live[-1].hit)
    return Summary(
        periods_completed=len(done),
        periods_hit=sum(r.hit for r in done),
        avg_completion=sum(r.completion for r in done) / len(done) if done else None,
        current_streak=current,
        best_streak=best,
        total_worked=sum(r.worked for r in results),
    )


# ------------------------------------------------------------ leaderboard


@dataclass(frozen=True)
class LeaderEntry:
    goal: Goal
    completion: float  # average share of the target reached per period
    periods: int  # finished periods averaged; 0 means only the current one so far
    hit_rate: float | None


def leaderboard(goals: list[Goal], results_by_goal: dict[int, list[PeriodResult]]) -> list[LeaderEntry]:
    """Goals ranked by average completion of finished periods, highest first.

    Goals with no finished period yet are ranked after the rest, by how far
    they are through the current one.
    """
    entries = []
    for g in goals:
        results = results_by_goal.get(g.id, [])
        done = [r for r in results if r.complete]
        live = [r for r in results if not r.complete]
        if done:
            s = summarize(results)
            entries.append(LeaderEntry(g, s.avg_completion, len(done), s.hit_rate))
        elif live:
            entries.append(LeaderEntry(g, live[-1].completion, 0, None))
    entries.sort(key=lambda e: (e.periods == 0, -e.completion))
    return entries


# --------------------------------------------------------------- patterns


@dataclass(frozen=True)
class Patterns:
    grid: list[list[int]]  # seconds by [weekday, Monday = 0][hour]
    session_count: int
    longest_session: int
    total_session_time: int

    @property
    def total(self) -> int:
        return sum(sum(row) for row in self.grid)

    @property
    def avg_session(self) -> int:
        return self.total_session_time // self.session_count if self.session_count else 0

    def weekday_totals(self) -> list[int]:
        return [sum(row) for row in self.grid]

    def hour_totals(self) -> list[int]:
        return [sum(self.grid[d][h] for d in range(7)) for h in range(24)]


def patterns(
    db: Database, start_ts: int, end_ts: int, now: int, goal_ids: set[int] | None = None
) -> Patterns:
    """When time was spent between start_ts and end_ts, split into hourly buckets."""
    grid = [[0] * 24 for _ in range(7)]
    count = longest = total = 0
    end_ts = min(end_ts, now)
    for s in db.sessions_between(start_ts, end_ts, now):
        if goal_ids is not None and s.goal_id not in goal_ids:
            continue
        duration = s.duration(now)
        count += 1
        total += duration
        longest = max(longest, duration)

        cur = max(s.start_ts, start_ts)
        stop = min(s.end_ts if s.end_ts is not None else now, end_ts)
        while cur < stop:
            dt = datetime.fromtimestamp(cur)
            next_hour = int((dt.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)).timestamp())
            chunk = min(stop, next_hour) - cur
            if chunk <= 0:  # guard against odd DST transitions
                chunk = stop - cur
            grid[dt.weekday()][dt.hour] += chunk
            cur += chunk
    return Patterns(grid=grid, session_count=count, longest_session=longest, total_session_time=total)


def last_two_days_share(p: Patterns, week_start_day: int) -> float | None:
    total = p.total
    if not total:
        return None
    last_two = [(week_start_day + 5) % 7, (week_start_day + 6) % 7]
    return sum(p.weekday_totals()[d] for d in last_two) / total


def best_window(hour_totals: list[int], width: int = 3) -> tuple[int, int]:
    """(start hour, seconds) of the busiest `width`-hour window, wrapping midnight."""
    best_start, best_sum = 0, -1
    for start in range(24):
        total = sum(hour_totals[(start + i) % 24] for i in range(width))
        if total > best_sum:
            best_start, best_sum = start, total
    return best_start, best_sum


# --------------------------------------------------------------- insights


def _pct(x: float) -> str:
    return f"{round(x * 100)}%"


def _b(text: str) -> str:
    return f"<b>{html.escape(text)}</b>"


def insights(
    summaries: dict[int, tuple[Goal, Summary]],
    results_by_goal: dict[int, list[PeriodResult]],
    pat: Patterns,
    week_start_day: int,
) -> list[str]:
    """Plain-language observations, as short HTML snippets. `pat` covers time goals only."""
    out: list[str] = []

    rated = [(g, s) for g, s in summaries.values() if s.hit_rate is not None]
    if len(rated) == 1:
        g, s = rated[0]
        out.append(
            f"You hit {_b(g.name)} in {s.periods_hit} of {s.periods_completed} finished "
            f"{g.periods_noun(s.periods_completed)} ({_pct(s.hit_rate)}), "
            f"reaching {_pct(s.avg_completion)} of the target on average."
        )
    elif len(rated) > 1:
        rated.sort(key=lambda gs: (gs[1].hit_rate, gs[1].avg_completion), reverse=True)
        g, s = rated[0]
        out.append(
            f"You hit {_b(g.name)} most often: {s.periods_hit} of {s.periods_completed} "
            f"{g.periods_noun(s.periods_completed)} ({_pct(s.hit_rate)})."
        )
        g, s = rated[-1]
        if s.hit_rate < rated[0][1].hit_rate:
            out.append(
                f"{_b(g.name)} is the hardest to hit: {s.periods_hit} of {s.periods_completed} "
                f"{g.periods_noun(s.periods_completed)} ({_pct(s.hit_rate)}), "
                f"averaging {_pct(s.avg_completion)} of the target."
            )

    t = trend(results_by_goal)
    if t is not None:
        diff = round((t.recent - t.before) * 100)
        if abs(diff) >= 5:
            direction = "up" if diff > 0 else "down"
            out.append(
                f"Lately you're reaching {_pct(t.recent)} of your targets, "
                f"{direction} from {_pct(t.before)} before."
            )
        else:
            out.append(f"You've been steady: about {_pct(t.recent)} of your targets lately.")

    if pat.total:
        days = pat.weekday_totals()
        busiest = max(range(7), key=lambda d: days[d])
        out.append(
            f"{_b(WEEKDAY_NAMES[busiest])} is your busiest day, with {_pct(days[busiest] / pat.total)} of your time."
        )
        start, secs = best_window(pat.hour_totals())
        out.append(
            f"Your peak hours are {_b(f'{start:02d}:00–{(start + 3) % 24:02d}:00')} "
            f"({_pct(secs / pat.total)} of your time)."
        )
        share = last_two_days_share(pat, week_start_day)
        if share is not None:
            if share >= 0.4:
                out.append(
                    f"You do {_pct(share)} of your work in the last two days of the week, "
                    "which suggests end-of-week catch-up."
                )
            elif share <= 0.15:
                out.append(
                    f"Only {_pct(share)} of your work happens in the last two days of the week; "
                    "you front-load your weeks."
                )
            else:
                out.append("Your time is spread fairly evenly through the week.")
        if pat.session_count:
            out.append(
                f"Your average session is {_b(format_duration(pat.avg_session))}; "
                f"the longest was {format_duration(pat.longest_session)}."
            )
    return out
