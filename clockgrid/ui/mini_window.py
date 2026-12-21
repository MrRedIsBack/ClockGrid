"""Pinned timer: a small window that stays on top of everything else.

It replaces the main window while pinned; closing it or pressing the back
button brings the main window back. It never stops the timer by itself.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from clockgrid.db import Goal
from clockgrid.ui.clock_card import ProgressRing, make_icon, style_toggle_button
from clockgrid.weeks import format_clock, format_duration

SCREEN_MARGIN = 24


class MiniWindow(QWidget):
    toggle_requested = Signal(int)  # start/stop the pinned goal's timer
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
        self._style_key: tuple | None = None
        self.setMinimumSize(210, 270)
        self.resize(240, 300)

        self.ring = ProgressRing()
        self.ring.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.detail_label = QLabel()
        self.detail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail_label.setEnabled(False)

        self.button = QPushButton()
        self.button.setObjectName("Toggle")
        self.button.setFixedHeight(36)
        self.button.setIconSize(QSize(14, 14))
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.clicked.connect(self._toggle)

        self.back_button = QPushButton()
        self.back_button.setObjectName("Round")
        self.back_button.setFixedSize(36, 36)
        self.back_button.setIconSize(QSize(16, 16))
        self.back_button.setIcon(make_icon("unpin", self.palette().color(QPalette.ColorRole.WindowText)))
        self.back_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_button.setToolTip("Back to full view")
        self.back_button.clicked.connect(self.close)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(self.button, 1)
        buttons.addWidget(self.back_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 14)
        layout.setSpacing(8)
        layout.addWidget(self.ring, 1)
        layout.addWidget(self.detail_label)
        layout.addLayout(buttons)

    def _toggle(self) -> None:
        if self.goal_id is not None:
            self.toggle_requested.emit(self.goal_id)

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

    def update_state(self, goal: Goal, worked: int, target: int, running_since: int | None, now: int) -> None:
        """`worked` and `target` are seconds in the goal's current period."""
        running = running_since is not None
        self.setWindowTitle(goal.name)
        self.ring.center_text = format_clock(now - running_since if running else 0)
        self.ring.set_values(worked / target if target else 0.0, goal.color)
        left = f"{format_duration(target - worked)} to go" if worked < target else "Goal hit"
        self.detail_label.setText(f"{format_duration(worked)} / {format_duration(target)} · {left}")

        key = (goal.color, running)
        if key != self._style_key:
            self._style_key = key
            self.setStyleSheet(
                style_toggle_button(self.button, QColor(goal.color), running)
                + "QPushButton#Round { background: transparent; border: 1px solid rgba(127, 127, 127, 0.35);"
                " border-radius: 18px; }"
                "QPushButton#Round:hover { background: rgba(127, 127, 127, 0.2); }"
            )
