<p align="center">
  <img src="clockgrid/assets/clockgrid.png" width="96" alt="ClockGrid icon">
</p>

<h1 align="center">ClockGrid</h1>

<p align="center">
  A desktop time tracker for daily, weekly and monthly goals. One clock per goal, a timer for whatever you're working on,
  and stats that show which goals you keep and which ones quietly slip.
</p>

<p align="center">
  <img src="docs/screenshots/this-week.png" width="860" alt="Goals: a grid of progress rings, one per goal">
</p>

## Why

"I'll do 6 hours of C++ this week" is easy to say and hard to check. ClockGrid turns each
goal into a ring that fills as you work, then keeps the score: hit rates, streaks, trends, and a
leaderboard that shows when one goal is eating the time meant for another.

## Features

### Goals
- **A clock per goal**, filling towards its target. Go past 100% and a second, darker lap shows the overshoot.
- **Daily, weekly, monthly or custom**: each goal resets on its own schedule ("30 minutes a day",
  "12 hours a month", "1 blog post every 2 weeks"), and its card shows how long is left.
- **Time or count goals**: track hours ("6 hours of C++") or a number of things ("6 LeetCode problems").
  Count goals get a **+1** button (and a − to undo) instead of a timer.
- **Timer or check-off**: press Start for live tracking, or hit ✓ afterwards to log time you spent
  away from the desk ("did 2h of networking tonight"), including a one-click "rest of target".
- **Pause and switch**: pause a timer and pick it up later, or start another goal and the first one
  pauses by itself with its time intact. Timers keep running while the app is closed.
- **Pin on top**: shrink the app to a small timer that floats above your other windows, with arrows
  to flip between goals.
- **Drag to reorder**: grab a card and drop it where you want it; the order is saved.
- **Fix-ups**: add, edit or delete sessions by hand for when you forget to press Start. Accidental clicks under a minute are discarded.

<p align="center">
  <img src="docs/screenshots/pinned.png" width="270" alt="Pinned timer: progress ring with elapsed time and percentage, Pause and Stop">
</p>

### Leaderboard
Goals ranked by the average share of their target you actually reach per day, week or month, with a nudge towards
whichever one is falling behind.

<p align="center">
  <img src="docs/screenshots/leaderboard.png" width="860" alt="Leaderboard ranking goals by average completion">
</p>

### History
Every day, week or month of a goal since you started, marked hit (✓), missed (✗) or in progress,
with its hit rate and streaks.

<p align="center">
  <img src="docs/screenshots/history.png" width="860" alt="History table of one goal's results per period">
</p>

### Stats
Filter by goal and by range (last 4, 12 or 26 weeks, or all time):

- Hit rate, average completion, streaks, total time and session lengths
- A chart of each period against its target (day by day, week by week or month by month)
- A weekday × hour heatmap of when you actually work
- Written insights: your most and least reliable goals, whether you're trending up or down,
  your busiest day, your peak hours, and whether you leave everything to the weekend

<p align="center">
  <img src="docs/screenshots/stats.png" width="860" alt="Stats page with summary tiles, insights, weekly chart and heatmap">
</p>

## Getting started

Requires Python 3.11+ on Windows.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e .[dev]
.venv\Scripts\python -m clockgrid
```

Or press **F5** in VS Code.

### Install as a Windows app

```powershell
.venv\Scripts\python -m pip install -e .[build]
.\build.ps1
```

This builds `ClockGrid.exe` with PyInstaller, installs it to `%LOCALAPPDATA%\Programs\ClockGrid` (no
admin rights needed) and adds it to the Start menu. To update the installed app after changing the
code, close ClockGrid and run the script again. `.\build.ps1 -NoInstall` only builds. To uninstall,
delete that folder and the Start menu shortcut.

## How the numbers work

- **Sessions and tallies are the source of truth.** Every number is derived from their timestamps, so
  editing a session updates the history, leaderboard and stats.
- **Periods follow the calendar.** Days start at midnight, weeks on your chosen first day, months on
  the 1st. Custom lengths ("every 3 days") count from the day the goal was created.
- **Targets are versioned per period.** Raising a target from 5h to 8h applies from the current period
  on; past periods are still judged against what you were aiming for at the time.
- **Only finished periods count** towards hit rates, averages and the leaderboard, so a half-done
  week never shows as a miss. A period with nothing logged does count as a miss.
- **Goals with different schedules compare fairly**: the leaderboard ranks by average % of target,
  whether a goal resets daily, weekly or monthly.
- **Sessions are split at period boundaries**, so a session running past midnight counts towards each
  day correctly. Everything follows local time, including daylight-saving changes.

## Your data

Everything stays on your machine in a single SQLite file at `%APPDATA%\ClockGrid\clockgrid.db`.
Set the `CLOCKGRID_DB` environment variable to use a different file.

## Development

```powershell
.venv\Scripts\python -m pytest                   # run the tests
.venv\Scripts\python tools\make_screenshots.py   # regenerate the README screenshots from demo data
.venv\Scripts\python tools\make_icon.py          # regenerate the app icon
```

| Path | What's there |
|---|---|
| `clockgrid/db.py` | SQLite storage: goals, sessions, tallies, per-period target snapshots, settings |
| `clockgrid/periods.py` | Daily, weekly, monthly and custom periods: boundaries and labels |
| `clockgrid/weeks.py` | Week boundaries and duration formatting |
| `clockgrid/stats.py` | Per-period results, streaks, leaderboard, heatmap and insights |
| `clockgrid/ui/` | The PySide6 interface: main window, pages, clock cards, charts and dialogs |
| `tests/` | pytest suite for the data and stats layers |
| `tools/` | Icon and screenshot generators |
| `build.ps1` | Builds and installs the Windows app |

The screenshots are rendered from a made-up demo database, never from your own data.
