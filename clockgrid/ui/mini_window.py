"""Pinned timer: a small window that stays on top of everything else.

It replaces the main window while pinned; closing it or pressing the unpin
button brings the main window back. It never stops the timer by itself.

The arrows flip through the other timers. Looking at another goal doesn't
touch the running timer; starting it does, and pauses the old one.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication, QPalette
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from clockgrid.db import Goal, TimerState
from clockgrid.ui.clock_card import ProgressRing
from clockgrid.ui.theme import TimerButtons, make_icon, round_button
from clockgrid.weeks import format_clock, format_duration

SCREEN_MARGIN = 24


class ElidedLabel(QLabel):
    """A centred, single-line label that ends in "…" when it doesn't fit."""

    def __init__(self) -> None:
        super().__init__()
        self._full = ""
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def set_full_text(self, text: str) -> None:
        self._full = text
        shown = self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, self.width())
        self.setText(shown)
        self.setToolTip(text if shown != text else "")

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        self.set_full_text(self._full)


class MiniWindow(QWidget):
    start_requested = Signal(int)
    pause_requested = Signal()
    stop_requested = Signal(int)
    step_requested = Signal(int)  # -1 or +1: show the previous or next timer
    unpinned = Signal()  # go back to the main window

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.Window
            | Qt.WindowType.CustomizeWindowHint
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowCloseButtonHint
            | Qt.WindowType.WindowStaysOnTopHint,
        )
        self.goal_id: int | None = None
        self._placed = False
        self.setWindowTitle("ClockGrid")
        self.setMinimumSize(250, 300)
        self.resize(270, 330)

        ink = self.palette().color(QPalette.ColorRole.WindowText)
        self.prev_button = self._arrow(make_icon("left", ink, 12), "Previous timer", -1)
        self.next_button = self._arrow(make_icon("right", ink, 12), "Next timer", 1)
        self.name_label = ElidedLabel()
        font = self.name_label.font()
        font.setPointSizeF(font.pointSizeF() * 1.15)
        font.setBold(True)
        self.name_label.setFont(font)
        header = QHBoxLayout()
        header.setSpacing(4)
        header.addWidget(self.prev_button)
        header.addWidget(self.name_label, 1)
        header.addWidget(self.next_button)

        self.ring = ProgressRing()
        self.ring.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.detail_label = ElidedLabel()
        self.detail_label.setEnabled(False)

        self.buttons = TimerButtons()
        self.buttons.started.connect(lambda: self.start_requested.emit(self.goal_id))
        self.buttons.paused.connect(self.pause_requested)
        self.buttons.stopped.connect(lambda: self.stop_requested.emit(self.goal_id))
        self.unpin_button = round_button("Unpin and go back to all goals")
        self.unpin_button.setIcon(make_icon("unpin", ink))
        self.unpin_button.clicked.connect(self.close)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.buttons, 1)
        row.addWidget(self.unpin_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 14)
        layout.setSpacing(8)
        layout.addLayout(header)
        layout.addWidget(self.ring, 1)
        layout.addWidget(self.detail_label)
        layout.addSpacing(2)
        layout.addLayout(row)

    def _arrow(self, icon, tooltip: str, step: int) -> QToolButton:
        button = QToolButton()
        button.setIcon(icon)
        button.setIconSize(QSize(12, 12))
        button.setFixedSize(28, 28)
        button.setToolTip(tooltip)
        button.setAccessibleName(tooltip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setStyleSheet(
            "QToolButton { border: none; border-radius: 6px; background: transparent; }"
            "QToolButton:hover { background: rgba(127, 127, 127, 0.22); }"
        )
        button.clicked.connect(lambda: self.step_requested.emit(step))
        return button

    def open_for(self, goal_id: int, near: QWidget) -> None:
        """Show the window for a goal. It first appears in the top-right corner
        of the screen `near` is on, then stays wherever it was moved to."""
        self.goal_id = goal_id
        if not self._placed:
            screen = near.screen() or QGuiApplication.primaryScreen()
            area = screen.availableGeometry()
            self.move(area.right() - self.width() - SCREEN_MARGIN, area.top() + SCREEN_MARGIN)
            self._placed = True
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        # Emitted before closing, so the main window is visible again by the
        # time this one goes and Qt doesn't quit the app.
        self.goal_id = None
        self.unpinned.emit()
        super().closeEvent(event)

    def update_state(
        self, goal: Goal, worked: int, target: int, timer: TimerState | None, other_running: str | None, can_step: bool
    ) -> None:
        """`worked` and `target` are seconds in the goal's current period.
        `other_running` names the goal being timed, if it isn't this one."""
        self.name_label.set_full_text(goal.name)
        self.prev_button.setVisible(can_step)
        self.next_button.setVisible(can_step)

        progress = worked / target if target else 0.0
        self.ring.center_text = format_clock(timer.elapsed if timer else 0)
        self.ring.sub_text = f"{round(progress * 100)}%" + (" ✓" if progress >= 1 else "")
        self.ring.set_values(progress, goal.color)

        if other_running:
            self.detail_label.set_full_text(f"{other_running} is still running")
        else:
            left = f"{format_duration(target - worked)} to go" if worked < target else "Goal hit"
            self.detail_label.set_full_text(f"{format_duration(worked)} / {format_duration(target)} · {left}")
        self.buttons.set_state(goal.color, bool(timer and timer.running), bool(timer and not timer.running))
