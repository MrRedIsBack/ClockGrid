"""Generate the README screenshots from a demo database.

Run from the project root:  .venv\\Scripts\\python tools\\make_screenshots.py

Uses a temporary database filled with 12 weeks of made-up sessions; your
real data is never read or changed. Windows are rendered without being
shown on screen.
"""

from __future__ import annotations

import random
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QFont, QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from clockgrid.db import Database  # noqa: E402
from clockgrid.ui.main_window import MainWindow  # noqa: E402

OUT = ROOT / "docs" / "screenshots"
WEEKS = 12

# name, colour, target per period (hours, or items for a count goal), unit (count goals only),
# period, how much of the target is usually reached, preferred start hours, preferred weekdays (Mon = 0)
GOALS = [
    ("C++ (learncpp.com)", "#4f8cff", 6, None, "week", 1.05, [7, 19, 20], [0, 1, 2, 3, 4]),
    ("Anki reviews", "#27ae60", 1 / 3, None, "day", 0.95, [7, 22], [0, 1, 2, 3, 4, 5, 6]),
    ("Side project: ClockGrid", "#bb6bd9", 8, None, "week", 0.82, [10, 14, 20], [5, 6, 6, 2]),
    ("LeetCode", "#f2994a", 6, "problems", "week", 0.8, [18, 19], [1, 3, 5, 6]),
    ("Technical reading", "#eb5757", 12, None, "month", 0.55, [8, 22], [0, 6, 6]),
]


def ts(day: date, hour: int, minute: int = 0) -> int:
    return int(datetime(day.year, day.month, day.day, hour, minute).timestamp())


def seed(db: Database, rng: random.Random) -> None:
    today = date.today()
    first = db.current_week_start() - timedelta(days=7 * (WEEKS - 1))
    created = ts(first, 9)
    now = int(time.time())
    busy: set[tuple[date, int]] = set()  # (day, hour) slots already used, to avoid overlaps

    goals = []
    for name, color, target, unit, period, rate, start_hours, weekdays in GOALS:
        if unit:
            goal = db.add_goal(name, color, target, kind="count", unit=unit, period_unit=period, created_at=created)
        else:
            goal = db.add_goal(name, color, round(target * 60), period_unit=period, created_at=created)
        goals.append(goal)

        start = db.period_start_for(goal, first)
        while start <= today:
            end = db.period_end_for(goal, start)
            days = [start + timedelta(days=i) for i in range((end - start).days)]
            usable = [d for d in days if d.weekday() in weekdays and d >= first] or [d for d in days if d >= first]
            # The current period is only partly done, in proportion to the time elapsed.
            elapsed = min(1.0, max(0.0, (now - ts(start, 0)) / (ts(end, 0) - ts(start, 0))))
            share = rate * rng.uniform(0.7, 1.35) * elapsed
            if goal.is_count:
                for _ in range(round(target * share)):
                    when = ts(rng.choice(usable), rng.choice(start_hours), rng.randint(0, 59))
                    if when < now:
                        db.add_tally(goal.id, now=when)
            else:
                planned = target * 3600 * share
                for _attempt in range(80):
                    if planned < 600:
                        break
                    day = rng.choice(usable)
                    hour = rng.choice(start_hours)
                    length = int(min(planned, rng.choice([1800, 2700, 3600, 5400, 7200])))
                    slots = {(day, hour + k) for k in range(-(-length // 3600))}
                    begin = ts(day, hour, rng.choice([0, 5, 10, 15]))
                    if slots & busy or begin + length > now:
                        continue
                    busy |= slots
                    db.add_session(goal.id, begin, begin + length)
                    planned -= length
            start = end

    # A timer running right now, to show the live state.
    db.start_timer(goals[0].id, now=now - 47 * 60 - 12)


def capture(app: QApplication, window: MainWindow, page: int, name: str, height: int) -> None:
    window.resize(1240, height)
    window.nav.button(page).click()
    for _ in range(10):
        app.processEvents()
    path = OUT / f"{name}.png"
    window.grab().save(str(path))
    print(f"Wrote {path.relative_to(ROOT)}")


def main() -> None:
    app = QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 10))
    app.setWindowIcon(QIcon(str(ROOT / "clockgrid" / "assets" / "clockgrid.ico")))
    OUT.mkdir(parents=True, exist_ok=True)

    db = Database(Path(tempfile.mkdtemp()) / "demo.db")
    seed(db, random.Random(7))

    window = MainWindow(db)
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.show()
    capture(app, window, 0, "this-week", 980)
    capture(app, window, 1, "leaderboard", 520)
    capture(app, window, 2, "history", 700)
    capture(app, window, 3, "stats", 1380)

    window.nav.button(0).click()
    window.mini.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.pin_timer(window.goals[0].id)
    for _ in range(10):
        app.processEvents()
    window.mini.grab().save(str(OUT / "pinned.png"))
    window.mini.close()
    window.close()
    db.close()


if __name__ == "__main__":
    main()
