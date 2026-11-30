"""Stats page: summary tiles, insights, a weekly chart and a when-you-work heatmap."""

from __future__ import annotations

import time
from datetime import date, timedelta

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from clockgrid import periods, stats
from clockgrid.db import Database, Goal, format_amount
from clockgrid.ui.charts import Heatmap, PeriodChart
from clockgrid.weeks import format_duration, week_bounds

ALL_GOALS_COLOR = "#4f8cff"
MAX_BARS = 30  # most recent periods shown in a goal's chart
RANGES = [("Last 4 weeks", 4), ("Last 12 weeks", 12), ("Last 26 weeks", 26), ("All time", None)]


def _pct(x: float | None) -> str:
    return "–" if x is None else f"{round(x * 100)}%"


def _swatch(color: str) -> QIcon:
    pix = QPixmap(12, 12)
    pix.fill(QColor(color))
    return QIcon(pix)


class Card(QFrame):
    """A titled, bordered section."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.setStyleSheet("#Card { background: palette(base); border: 1px solid palette(mid); border-radius: 10px; }")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(16, 12, 16, 14)
        self.title = QLabel(title)
        font = self.title.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 1.1)
        self.title.setFont(font)
        self.body.addWidget(self.title)


class StatTile(Card):
    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(title, parent)
        self.title.setEnabled(False)
        font = self.title.font()
        font.setBold(False)
        self.title.setFont(font)
        self.value = QLabel("–")
        vfont = self.value.font()
        vfont.setPointSizeF(vfont.pointSizeF() * 2)
        vfont.setBold(True)
        self.value.setFont(vfont)
        self.caption = QLabel()
        self.caption.setEnabled(False)
        self.body.addWidget(self.value)
        self.body.addWidget(self.caption)

    def set(self, title: str, value: str, caption: str) -> None:
        self.title.setText(title)
        self.value.setText(value)
        self.caption.setText(caption)


class StatsTab(QWidget):
    def __init__(self, db: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db

        self.goal_combo = QComboBox()
        self.goal_combo.setMinimumWidth(180)
        self.range_combo = QComboBox()
        for label, weeks in RANGES:
            self.range_combo.addItem(label, weeks)
        self.range_combo.setCurrentIndex(1)
        self.goal_combo.currentIndexChanged.connect(self.refresh)
        self.range_combo.currentIndexChanged.connect(self.refresh)

        filters = QHBoxLayout()
        filters.addWidget(QLabel("Goal"))
        filters.addWidget(self.goal_combo)
        filters.addSpacing(16)
        filters.addWidget(QLabel("Range"))
        filters.addWidget(self.range_combo)
        filters.addStretch(1)

        self.tiles = [StatTile("") for _ in range(6)]
        tiles = QGridLayout()
        tiles.setSpacing(12)
        for i, tile in enumerate(self.tiles):
            tiles.addWidget(tile, i // 3, i % 3)

        self.insights_card = Card("Insights")
        self.insights_label = QLabel()
        self.insights_label.setWordWrap(True)
        self.insights_label.setTextFormat(Qt.TextFormat.RichText)
        self.insights_card.body.addWidget(self.insights_label)

        self.chart_card = Card("Week by week")
        self.chart = PeriodChart()
        chart_note = QLabel("* week in progress. Hover a bar for details.")
        chart_note.setEnabled(False)
        self.chart_card.body.addWidget(self.chart)
        self.chart_card.body.addWidget(chart_note)

        self.heatmap_card = Card("When you work")
        self.heatmap = Heatmap()
        heat_note = QLabel("Stronger colour means more time. Hover a cell for details.")
        heat_note.setEnabled(False)
        self.heatmap_card.body.addWidget(self.heatmap)
        self.heatmap_card.body.addWidget(heat_note)

        content = QWidget()
        body = QVBoxLayout(content)
        body.setContentsMargins(0, 0, 8, 0)
        body.setSpacing(14)
        body.addLayout(tiles)
        body.addWidget(self.insights_card)
        body.addWidget(self.chart_card)
        body.addWidget(self.heatmap_card)
        body.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(content)

        self.empty_label = QLabel("No stats yet. Add a goal and track some time first.")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setEnabled(False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(12)
        layout.addLayout(filters)
        layout.addWidget(scroll, 1)
        layout.addWidget(self.empty_label, 1)
        self._scroll = scroll

    # ------------------------------------------------------------ filters

    def _sync_goal_combo(self, goals: list[Goal]) -> None:
        selected = self.goal_combo.currentData()
        self.goal_combo.blockSignals(True)
        self.goal_combo.clear()
        self.goal_combo.addItem("All goals", None)
        for g in goals:
            self.goal_combo.addItem(_swatch(g.color), g.name + ("  (archived)" if g.archived else ""), g.id)
        index = self.goal_combo.findData(selected)
        self.goal_combo.setCurrentIndex(index if index >= 0 else 0)
        self.goal_combo.blockSignals(False)

    # ------------------------------------------------------------ refresh

    def refresh(self) -> None:
        now = int(time.time())
        today = date.today()
        current = self.db.current_week_start()
        all_goals = self.db.goals(include_archived=True)
        self._sync_goal_combo(all_goals)

        has_data = bool(all_goals)
        self._scroll.setVisible(has_data)
        self.empty_label.setVisible(not has_data)
        if not has_data:
            return

        n_weeks = self.range_combo.currentData()
        first_day: date | None = current - timedelta(days=7 * (n_weeks - 1)) if n_weeks else None

        goal_id = self.goal_combo.currentData()
        goals = [g for g in all_goals if goal_id is None or g.id == goal_id]
        results = {
            gid: stats.since(rs, first_day)
            for gid, rs in stats.period_results(self.db, goals, today, now).items()
        }
        results = {gid: rs for gid, rs in results.items() if rs}
        goals = [g for g in goals if g.id in results]
        summaries = {g.id: (g, stats.summarize(results[g.id])) for g in goals}
        # Hours, counts, days and months can't be added together, so totals use
        # timed goals and the combined chart uses weekly timed goals.
        timed = {g.id: results[g.id] for g in goals if not g.is_count}
        weekly_timed = {
            g.id: results[g.id]
            for g in goals
            if not g.is_count and (g.period_unit, g.period_count) == (periods.WEEK, 1)
        }

        start_ts = week_bounds(first_day)[0] if first_day else 0
        end_ts = week_bounds(current)[1]
        pattern = stats.patterns(self.db, start_ts, end_ts, now, set(timed))

        selected = goals[0] if goal_id is not None and goals else None
        color = selected.color if selected else ALL_GOALS_COLOR
        if selected:
            self._fill_goal_tiles(selected, summaries[selected.id][1], results[selected.id], pattern)
        else:
            self._fill_all_tiles(results, timed, pattern)

        lines = stats.insights(summaries, results, pattern, self.db.week_start_day)
        if not any(r.complete for rs in results.values() for r in rs):
            lines.insert(0, "Hit rates and averages appear once a goal has a finished period.")
        self.insights_label.setText(
            "<ul style='margin-left:-24px'>" + "".join(f"<li style='margin-bottom:4px'>{l}</li>" for l in lines) + "</ul>"
            if lines
            else "Track some time to see insights here."
        )

        if selected:
            chart_results = results[selected.id][-MAX_BARS:]
            title = {periods.DAY: "Day by day", periods.MONTH: "Month by month"}.get(
                selected.period_unit if selected.period_count == 1 else "", "Period by period"
            )
            if (selected.period_unit, selected.period_count) == (periods.WEEK, 1):
                title = "Week by week"
        else:
            chart_results = stats.combine(weekly_timed)
            title = "Week by week (weekly timed goals combined)"
        self.chart_card.setVisible(bool(chart_results))
        self.chart_card.title.setText(title)
        self.chart.set_data(chart_results, color, selected)

        self.heatmap_card.setVisible(bool(timed))
        self.heatmap.set_data(pattern.grid, self.db.week_start_day, color)

    def _fill_goal_tiles(
        self, goal: Goal, s: stats.Summary, results: list[stats.PeriodResult], p: stats.Patterns
    ) -> None:
        def amount(value: int) -> str:
            return str(value) if goal.is_count else format_duration(value)

        def n_periods(n: int) -> str:
            return f"{n} {goal.periods_noun(n)}"

        current = next((r for r in results if not r.complete), None)
        noun = goal.periods_noun(1)
        this = "Today" if noun == "day" else f"This {noun}"
        t = self.tiles
        t[0].set("Hit rate", _pct(s.hit_rate), f"{s.periods_hit} of {n_periods(s.periods_completed)} hit")
        t[1].set("Average completion", _pct(s.avg_completion), f"of the target per {noun}")
        t[2].set("Current streak", n_periods(s.current_streak), f"best: {n_periods(s.best_streak)}")
        if current:
            t[3].set(
                this,
                _pct(current.completion),
                f"{amount(current.worked)} of {format_amount(goal, current.target)}",
            )
        else:
            t[3].set(this, "–", "not tracked right now")
        if goal.is_count:
            done = [r for r in results if r.complete]
            t[4].set("Total done", format_amount(goal, s.total_worked), "in this range")
            t[5].set(
                f"Average per {noun}",
                f"{sum(r.worked for r in done) / len(done):.1f}" if done else "–",
                f"{goal.unit or 'items'} in finished {goal.periods_noun(2)}",
            )
        else:
            t[4].set("Total time", format_duration(s.total_worked), "in this range")
            t[5].set(
                "Average session",
                format_duration(p.avg_session) if p.session_count else "–",
                f"{p.session_count} sessions · longest {format_duration(p.longest_session)}",
            )

    def _fill_all_tiles(
        self,
        results: dict[int, list[stats.PeriodResult]],
        timed: dict[int, list[stats.PeriodResult]],
        p: stats.Patterns,
    ) -> None:
        flat = [r for rs in results.values() for r in rs]
        overall = stats.summarize(flat)  # hit rate and average across every goal's periods
        live = [rs[-1] for rs in results.values() if rs and not rs[-1].complete]
        total_time = sum(r.worked for rs in timed.values() for r in rs)
        t = self.tiles
        t[0].set("Hit rate", _pct(overall.hit_rate), f"{overall.periods_hit} of {overall.periods_completed} goal periods hit")
        t[1].set("Average completion", _pct(overall.avg_completion), "of each goal's target")
        t[2].set(
            "Right now",
            _pct(sum(r.completion for r in live) / len(live)) if live else "–",
            "average across current periods" if live else "no goals in progress",
        )
        t[3].set("Total time", format_duration(total_time), "on timed goals in this range")
        t[4].set("Sessions", str(p.session_count), "in this range")
        t[5].set(
            "Average session",
            format_duration(p.avg_session) if p.session_count else "–",
            f"longest {format_duration(p.longest_session)}",
        )
