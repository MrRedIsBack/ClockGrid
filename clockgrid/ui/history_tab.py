"""History page: every period of one goal, newest first, marked hit or missed.

Goals can repeat daily, weekly, monthly or on a custom schedule, so their
periods don't line up in one table; the page shows one goal at a time.
"""

from __future__ import annotations

import time
from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from clockgrid import periods, stats
from clockgrid.db import Database, Goal, format_amount
from clockgrid.weeks import format_duration

HIT_TINT = QColor(39, 174, 96, 55)
MISS_TINT = QColor(235, 87, 87, 40)


def _swatch(color: str) -> QIcon:
    pix = QPixmap(12, 12)
    pix.fill(QColor(color))
    return QIcon(pix)


class HistoryTab(QWidget):
    def __init__(self, db: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db

        self.goal_combo = QComboBox()
        self.goal_combo.setMinimumWidth(220)
        self.goal_combo.currentIndexChanged.connect(self.refresh)
        self.summary = QLabel()
        self.summary.setEnabled(False)
        top = QHBoxLayout()
        top.addWidget(QLabel("Goal"))
        top.addWidget(self.goal_combo)
        top.addSpacing(12)
        top.addWidget(self.summary, 1)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Period", "Done", "Target", "%", "Result"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setWordWrap(False)
        self.table.setShowGrid(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeaderItem(0).setTextAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

        self.caption = QLabel("Hit rates and streaks count finished periods only.")
        self.caption.setEnabled(False)

        self.empty_label = QLabel("No history yet. Add a goal and track some time first.")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setEnabled(False)

        self.content = QWidget()
        content = QVBoxLayout(self.content)
        content.setContentsMargins(0, 0, 0, 0)
        content.addLayout(top)
        content.addWidget(self.table, 1)
        content.addWidget(self.caption)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.addWidget(self.content, 1)
        layout.addWidget(self.empty_label, 1)

    def _sync_goal_combo(self, goals: list[Goal]) -> None:
        selected = self.goal_combo.currentData()
        self.goal_combo.blockSignals(True)
        self.goal_combo.clear()
        for g in goals:
            label = f"{g.name}  ·  {g.period_text}" + ("  (archived)" if g.archived else "")
            self.goal_combo.addItem(_swatch(g.color), label, g.id)
        index = self.goal_combo.findData(selected)
        self.goal_combo.setCurrentIndex(index if index >= 0 else 0)
        self.goal_combo.blockSignals(False)

    def refresh(self) -> None:
        goals = self.db.goals(include_archived=True)
        self._sync_goal_combo(goals)
        self.content.setVisible(bool(goals))
        self.empty_label.setVisible(not goals)
        goal = next((g for g in goals if g.id == self.goal_combo.currentData()), None)
        if goal is None:
            return

        results = stats.period_results(self.db, [goal], date.today(), int(time.time()))[goal.id]
        s = stats.summarize(results)
        if s.hit_rate is None:
            self.summary.setText("No finished periods yet.")
        else:
            self.summary.setText(
                f"Hit {s.periods_hit} of {s.periods_completed} {goal.periods_noun(s.periods_completed)}"
                f" ({round(s.hit_rate * 100)}%)  ·  current streak {s.current_streak}"
                f"  ·  best {s.best_streak}"
            )

        rows = list(reversed(results))
        self.table.setRowCount(len(rows))
        for row, r in enumerate(rows):
            label = periods.format_period(goal.period_unit, goal.period_count, r.start, r.end)
            if not r.complete:
                label += "  (current)"
            result = "…  In progress" if not r.complete else ("✓  Hit" if r.hit else "✗  Missed")
            done = str(r.worked) if goal.is_count else format_duration(r.worked)
            cells = [label, done, format_amount(goal, r.target), f"{round(r.completion * 100)}%", result]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if col:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if r.complete and col == len(cells) - 1:
                    item.setBackground(HIT_TINT if r.hit else MISS_TINT)
                self.table.setItem(row, col, item)
