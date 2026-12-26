"""A single goal's clock: a progress ring, its time, and its buttons."""

from __future__ import annotations

from PySide6.QtCore import QMimeData, QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QIcon, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from clockgrid import periods
from clockgrid.db import Goal, TimerState, format_amount
from clockgrid.ui.theme import CONTROL_HEIGHT, TimerButtons, make_icon, round_button, tinted_style
from clockgrid.weeks import format_clock, format_duration

CARD_WIDTH = 250
CARD_MIME = "application/x-clockgrid-goal"


class ProgressRing(QWidget):
    """A ring that fills clockwise from the top. Past 100% a second, darker
    lap is drawn over the first so overshooting is visible."""

    THICKNESS = 14

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._progress = 0.0
        self._color = QColor("#4f8cff")
        self.center_text: str | None = None  # shown instead of the percentage when set
        self.sub_text: str | None = None  # smaller line under the centre text
        self.setMinimumSize(150, 150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(170, 170)

    def set_values(self, progress: float, color: str) -> None:
        self._progress = max(0.0, progress)
        self._color = QColor(color)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = self.THICKNESS
        side = min(self.width(), self.height()) - t - 2
        rect = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)

        pen = QPen(QColor(self._color), t)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)

        track = QColor(self._color)
        track.setAlpha(45)
        pen.setColor(track)
        p.setPen(pen)
        p.drawArc(rect, 0, 360 * 16)

        first = min(self._progress, 1.0)
        if first > 0:
            pen.setColor(self._color)
            p.setPen(pen)
            p.drawArc(rect, 90 * 16, -round(first * 360 * 16))
        if self._progress > 1.0:
            pen.setColor(self._color.darker(160))
            p.setPen(pen)
            p.drawArc(rect, 90 * 16, -round(min(self._progress - 1.0, 1.0) * 360 * 16))

        p.setPen(self.palette().color(QPalette.ColorRole.WindowText))
        font = QFont(self.font())
        font.setPixelSize(max(12, int(side / 6)))
        font.setBold(True)
        p.setFont(font)
        if self.center_text is not None:
            label = self.center_text
        else:
            label = f"{round(self._progress * 100)}%"
            if self._progress >= 1.0:
                label += " ✓"
        if self.sub_text is None:
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
        else:
            p.drawText(rect.translated(0, -side * 0.07), Qt.AlignmentFlag.AlignCenter, label)
            font.setPixelSize(max(11, int(side / 11)))
            p.setFont(font)
            muted = QColor(self.palette().color(QPalette.ColorRole.WindowText))
            muted.setAlpha(170)
            p.setPen(muted)
            p.drawText(rect.translated(0, side * 0.11), Qt.AlignmentFlag.AlignCenter, self.sub_text)
        p.end()


class ClockCard(QFrame):
    start_requested = Signal(int)  # start or resume a time goal's timer
    pause_requested = Signal()
    stop_requested = Signal(int)
    tally_added = Signal(int)  # +1 on a count goal
    tally_undone = Signal(int)  # undo the last +1 on a count goal
    log_requested = Signal(int)  # log time for a time goal without the timer
    pin_requested = Signal(int)  # show the timer in a small always-on-top window
    edit_requested = Signal(int)
    archive_requested = Signal(int)
    delete_requested = Signal(int)
    drag_finished = Signal(bool)  # True if dropped in the grid, False if cancelled

    def __init__(self, goal_id: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.goal_id = goal_id
        self._style_key: tuple | None = None
        self._press_pos: QPoint | None = None
        self._is_count = False
        self._running = False
        self.setCursor(Qt.CursorShape.OpenHandCursor)  # hints that cards can be dragged
        self.setObjectName("ClockCard")
        self.setFixedWidth(CARD_WIDTH)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)  # don't stretch in tall windows

        self.name_label = QLabel()
        self.name_label.setWordWrap(True)
        name_font = self.name_label.font()
        name_font.setPointSizeF(name_font.pointSizeF() * 1.25)
        name_font.setBold(True)
        self.name_label.setFont(name_font)
        self.name_label.setMinimumHeight(28)
        self.name_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        ink = QColor(self.palette().color(QPalette.ColorRole.WindowText))
        ink.setAlpha(190)
        self.edit_button = self._icon_button(make_icon("edit", ink), "Edit goal")
        self.edit_button.clicked.connect(lambda: self.edit_requested.emit(self.goal_id))
        more_button = self._icon_button(make_icon("more", ink), "More")
        more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu = self._build_menu()
        self.menu.aboutToShow.connect(self._update_menu)
        more_button.setMenu(self.menu)

        title = QHBoxLayout()
        title.setSpacing(2)
        title.addWidget(self.name_label, 1)
        title.addWidget(self.edit_button, 0, Qt.AlignmentFlag.AlignTop)
        title.addWidget(more_button, 0, Qt.AlignmentFlag.AlignTop)

        self.period_label = QLabel()  # e.g. "Weekly · 3 days left"
        self.period_label.setEnabled(False)

        # Tall enough for a two-line name, so rings line up across cards.
        header = QWidget()
        header.setFixedHeight(
            self.name_label.fontMetrics().lineSpacing() * 2 + self.period_label.fontMetrics().lineSpacing() + 6
        )
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(0)
        header_layout.addLayout(title)
        header_layout.addWidget(self.period_label)
        header_layout.addStretch(1)

        self.ring = ProgressRing()

        self.time_label = QLabel()
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        time_font = self.time_label.font()
        time_font.setPointSizeF(time_font.pointSizeF() * 1.15)
        self.time_label.setFont(time_font)

        self.detail_label = QLabel()
        self.detail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail_label.setEnabled(False)  # greyed-out secondary text

        # Time goals: log time by hand, the timer, and pin it on top.
        self.log_button = round_button("Log time without the timer")
        self.log_button.clicked.connect(lambda: self.log_requested.emit(self.goal_id))
        self.timer_buttons = TimerButtons()
        self.timer_buttons.started.connect(lambda: self.start_requested.emit(self.goal_id))
        self.timer_buttons.paused.connect(self.pause_requested)
        self.timer_buttons.stopped.connect(lambda: self.stop_requested.emit(self.goal_id))
        self.pin_button = round_button("Pin on top of other windows")
        self.pin_button.clicked.connect(lambda: self.pin_requested.emit(self.goal_id))

        # Count goals: undo and "+1".
        self.undo_button = round_button("Undo the last one")
        self.undo_button.setIcon(make_icon("minus", self.palette().color(QPalette.ColorRole.WindowText)))
        self.undo_button.clicked.connect(lambda: self.tally_undone.emit(self.goal_id))
        self.add_button = QPushButton(" Add 1")
        self.add_button.setObjectName("Add")
        self.add_button.setFixedHeight(CONTROL_HEIGHT)
        self.add_button.setIconSize(QSize(12, 12))
        self.add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_button.clicked.connect(lambda: self.tally_added.emit(self.goal_id))

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(self.undo_button)
        buttons.addWidget(self.add_button, 1)
        buttons.addWidget(self.log_button)
        buttons.addWidget(self.timer_buttons, 1)
        buttons.addWidget(self.pin_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(6)
        layout.addWidget(header)
        layout.addWidget(self.ring)
        layout.addWidget(self.time_label)
        layout.addWidget(self.detail_label)
        layout.addSpacing(4)
        layout.addLayout(buttons)

        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(
            lambda pos: self.menu.exec(self.mapToGlobal(pos))
        )

    # ------------------------------------------------------- drag to reorder

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self._press_pos = None
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._press_pos is None or not event.buttons() & Qt.MouseButton.LeftButton:
            return super().mouseMoveEvent(event)
        if (event.position().toPoint() - self._press_pos).manhattanLength() < QApplication.startDragDistance():
            return
        hotspot, self._press_pos = self._press_pos, None

        mime = QMimeData()
        mime.setData(CARD_MIME, str(self.goal_id).encode())
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(self.grab())
        drag.setHotSpot(hotspot)

        # Leave a faded copy behind to show where the card will land.
        fade = QGraphicsOpacityEffect(self)
        fade.setOpacity(0.3)
        self.setGraphicsEffect(fade)
        result = drag.exec(Qt.DropAction.MoveAction)
        self.setGraphicsEffect(None)
        self.drag_finished.emit(result == Qt.DropAction.MoveAction)

    @staticmethod
    def _icon_button(icon: QIcon, tooltip: str) -> QToolButton:
        button = QToolButton()
        button.setIcon(icon)
        button.setIconSize(QSize(16, 16))
        button.setFixedSize(28, 28)
        button.setToolTip(tooltip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    def _build_menu(self) -> QMenu:
        menu = QMenu(self)
        self.edit_action = menu.addAction("Edit goal…", lambda: self.edit_requested.emit(self.goal_id))
        self.log_action = menu.addAction("Log time…", lambda: self.log_requested.emit(self.goal_id))
        menu.addAction("Archive", lambda: self.archive_requested.emit(self.goal_id))
        menu.addSeparator()
        menu.addAction("Delete…", lambda: self.delete_requested.emit(self.goal_id))
        return menu

    def _update_menu(self) -> None:
        self.edit_action.setEnabled(not self._running)
        self.log_action.setVisible(not self._is_count)

    def update_state(
        self, goal: Goal, worked: int, target: int, timer: TimerState | None, now: int, period_end_ts: int
    ) -> None:
        """`worked` and `target` are for the goal's current period, in its base
        unit: seconds for a time goal, items for a count goal."""
        self._is_count = goal.is_count
        progress = worked / target if target else 0.0
        running = self._running = bool(timer and timer.running)
        paused = bool(timer and not timer.running)
        self.edit_button.setEnabled(not running)
        self.edit_button.setToolTip("Pause or stop the timer to edit this goal" if running else "Edit goal")

        self.name_label.setText(goal.name)
        self.period_label.setText(f"{goal.period_text} · {periods.time_left(period_end_ts, now)}")
        self.ring.set_values(progress, goal.color)
        for widget in (self.undo_button, self.add_button):
            widget.setVisible(goal.is_count)
        for widget in (self.timer_buttons, self.pin_button):
            widget.setVisible(not goal.is_count)
        # Pause and Stop need the room; "Log time" stays in the menu.
        self.log_button.setVisible(not goal.is_count and timer is None)
        self.undo_button.setEnabled(worked > 0)

        if goal.is_count:
            self.time_label.setText(f"{worked} / {format_amount(goal, target)}")
            if worked >= target:
                extra = worked - target
                self.detail_label.setText(f"Goal hit · {extra} extra" if extra else "Goal hit")
            else:
                self.detail_label.setText(f"{target - worked} to go")
        else:
            self.time_label.setText(f"{format_duration(worked)} / {format_duration(target)}")
            if timer:
                self.detail_label.setText(f"{'Running' if running else 'Paused'} · {format_clock(timer.elapsed)}")
            elif worked >= target:
                over = worked - target
                self.detail_label.setText(f"Goal hit · {format_duration(over)} over" if over >= 60 else "Goal hit")
            else:
                self.detail_label.setText(f"{format_duration(target - worked)} to go")

        self.timer_buttons.set_state(goal.color, running, paused)
        self._apply_style(goal.color, running)

    def _apply_style(self, color: str, running: bool) -> None:
        key = (color, running)
        if key == self._style_key:
            return
        self._style_key = key
        self.log_button.setIcon(make_icon("check", color))
        self.pin_button.setIcon(make_icon("pin", color))
        self.add_button.setIcon(make_icon("plus", color, 12))
        # Same border width either way, so nothing shifts when a timer starts.
        border = color if running else "rgba(127, 127, 127, 0.18)"
        self.setStyleSheet(
            f"#ClockCard {{ background: palette(base); border: 2px solid {border}; border-radius: 12px; }}"
            + tinted_style("#Add", color)
            + "QToolButton { border: none; border-radius: 6px; background: transparent; }"
            "QToolButton:hover { background: rgba(127, 127, 127, 0.22); }"
            "QToolButton::menu-indicator { image: none; width: 0; }"
        )
