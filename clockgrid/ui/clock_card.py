"""A single goal's clock: a progress ring, its time, and a start/stop button."""

from __future__ import annotations

from PySide6.QtCore import QMimeData, QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QIcon, QPainter, QPalette, QPen, QPixmap, QPolygonF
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
from clockgrid.db import Goal, format_amount
from clockgrid.weeks import format_clock, format_duration

CARD_WIDTH = 240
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
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
        p.end()


def make_icon(kind: str, color: QColor, size: int = 16) -> QIcon:
    """Small crisp icons drawn in code: play, stop, edit (pencil) and more (dots)."""
    scale = 2
    pix = QPixmap(size * scale, size * scale)
    pix.setDevicePixelRatio(scale)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = float(size)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    if kind == "play":
        pen = QPen(color, s * 0.1)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.drawPolygon(QPolygonF([QPointF(s * 0.3, s * 0.2), QPointF(s * 0.3, s * 0.8), QPointF(s * 0.8, s * 0.5)]))
    elif kind == "stop":
        p.drawRoundedRect(QRectF(s * 0.24, s * 0.24, s * 0.52, s * 0.52), s * 0.1, s * 0.1)
    elif kind == "edit":
        pen = QPen(color, s * 0.13)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(s * 0.36, s * 0.64), QPointF(s * 0.78, s * 0.22))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(QPolygonF([QPointF(s * 0.16, s * 0.84), QPointF(s * 0.22, s * 0.6), QPointF(s * 0.4, s * 0.78)]))
    elif kind == "more":
        for x in (0.25, 0.5, 0.75):
            p.drawEllipse(QPointF(s * x, s * 0.5), s * 0.08, s * 0.08)
    elif kind == "check":
        pen = QPen(color, s * 0.13)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPolyline(QPolygonF([QPointF(s * 0.2, s * 0.52), QPointF(s * 0.42, s * 0.74), QPointF(s * 0.8, s * 0.28)]))
    elif kind in ("pin", "unpin"):  # a window with an arrow into, or out of, its corner
        pen = QPen(color, s * 0.09)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(s * 0.12, s * 0.12, s * 0.76, s * 0.76), s * 0.14, s * 0.14)
        inner, outer = QPointF(s * 0.34, s * 0.66), QPointF(s * 0.66, s * 0.34)
        p.drawLine(inner, outer)
        tip, back = (outer, -1) if kind == "pin" else (inner, 1)
        p.drawLine(tip, QPointF(tip.x() + back * s * 0.22, tip.y()))
        p.drawLine(tip, QPointF(tip.x(), tip.y() - back * s * 0.22))
    elif kind in ("plus", "minus"):
        pen = QPen(color, s * 0.14)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(s * 0.22, s * 0.5), QPointF(s * 0.78, s * 0.5))
        if kind == "plus":
            p.drawLine(QPointF(s * 0.5, s * 0.22), QPointF(s * 0.5, s * 0.78))
    p.end()
    return QIcon(pix)


def _text_on(color: QColor) -> str:
    """Black or white, whichever reads better on the given background."""
    luminance = 0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()
    return "#1a1a1a" if luminance > 165 else "#ffffff"


def style_toggle_button(button: QPushButton, color: QColor, running: bool, is_count: bool = False) -> str:
    """Set the main button's text and icon, and return the stylesheet for it:
    tinted with the goal's colour when idle, solid while the timer runs."""
    if running:
        text = _text_on(color)
        button.setText(" Stop")
        button.setIcon(make_icon("stop", QColor(text)))
        return (
            f"QPushButton#Toggle {{ background: {color.name()}; color: {text}; border: 1px solid {color.name()};"
            " border-radius: 18px; font-weight: bold; }"
            f"QPushButton#Toggle:hover {{ background: {color.darker(112).name()}; }}"
        )
    button.setText(" Add 1" if is_count else " Start")
    button.setIcon(make_icon("plus" if is_count else "play", color))
    rgb = f"{color.red()}, {color.green()}, {color.blue()}"
    return (
        f"QPushButton#Toggle {{ background: rgba({rgb}, 0.14); color: palette(text);"
        f" border: 1px solid rgba({rgb}, 0.55); border-radius: 18px; font-weight: bold; }}"
        f"QPushButton#Toggle:hover {{ background: rgba({rgb}, 0.26); }}"
        f"QPushButton#Toggle:pressed {{ background: rgba({rgb}, 0.36); }}"
    )


class ClockCard(QFrame):
    toggle_requested = Signal(int)  # start/stop a time goal's timer
    tally_added = Signal(int)  # +1 on a count goal
    tally_undone = Signal(int)  # undo the last +1 on a count goal
    log_requested = Signal(int)  # log time for a time goal without the timer
    pin_requested = Signal(int)  # show the running timer in a small always-on-top window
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

        self.name_label = QLabel()
        self.name_label.setWordWrap(True)
        name_font = self.name_label.font()
        name_font.setPointSizeF(name_font.pointSizeF() * 1.25)
        name_font.setBold(True)
        self.name_label.setFont(name_font)
        # Room for two lines, so rings line up whether or not a name wraps.
        self.name_label.setFixedHeight(self.name_label.fontMetrics().lineSpacing() * 2 + 2)
        self.name_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)

        ink = QColor(self.palette().color(QPalette.ColorRole.WindowText))
        ink.setAlpha(190)
        self.edit_button = self._icon_button(make_icon("edit", ink), "Edit goal")
        self.edit_button.clicked.connect(lambda: self.edit_requested.emit(self.goal_id))
        more_button = self._icon_button(make_icon("more", ink), "More")
        more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu = self._build_menu()
        self.menu.aboutToShow.connect(self._update_menu)
        more_button.setMenu(self.menu)

        header = QHBoxLayout()
        header.setSpacing(2)
        header.addWidget(self.name_label, 1)
        header.addWidget(self.edit_button, 0, Qt.AlignmentFlag.AlignTop)
        header.addWidget(more_button, 0, Qt.AlignmentFlag.AlignTop)

        self.period_label = QLabel()  # e.g. "Weekly · 3 days left"
        self.period_label.setEnabled(False)

        self.ring = ProgressRing()

        self.time_label = QLabel()
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        time_font = self.time_label.font()
        time_font.setPointSizeF(time_font.pointSizeF() * 1.15)
        self.time_label.setFont(time_font)

        self.detail_label = QLabel()
        self.detail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail_label.setEnabled(False)  # greyed-out secondary text

        self.button = QPushButton("Start")
        self.button.setObjectName("Toggle")
        self.button.setFixedHeight(36)
        self.button.setIconSize(QSize(14, 14))
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.clicked.connect(self._main_clicked)

        # Count goals get a small undo button beside "+1".
        self.undo_button = QPushButton()
        self.undo_button.setObjectName("Undo")
        self.undo_button.setFixedSize(36, 36)
        self.undo_button.setIconSize(QSize(14, 14))
        self.undo_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.undo_button.setToolTip("Undo the last one")
        self.undo_button.clicked.connect(lambda: self.tally_undone.emit(self.goal_id))
        self.undo_button.hide()

        # Time goals get a button to log time done away from the timer.
        self.log_button = QPushButton()
        self.log_button.setObjectName("Undo")  # same round style as the undo button
        self.log_button.setFixedSize(36, 36)
        self.log_button.setIconSize(QSize(16, 16))
        self.log_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.log_button.setToolTip("Log time without the timer")
        self.log_button.clicked.connect(lambda: self.log_requested.emit(self.goal_id))

        # While the timer runs, it can be pinned on top of other windows.
        self.pin_button = QPushButton()
        self.pin_button.setObjectName("Undo")
        self.pin_button.setFixedSize(36, 36)
        self.pin_button.setIconSize(QSize(16, 16))
        self.pin_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pin_button.setToolTip("Keep on top")
        self.pin_button.clicked.connect(lambda: self.pin_requested.emit(self.goal_id))
        self.pin_button.hide()

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(self.undo_button)
        buttons.addWidget(self.log_button)
        buttons.addWidget(self.button, 1)
        buttons.addWidget(self.pin_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(6)
        layout.addLayout(header)
        layout.addWidget(self.period_label)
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
        menu.addAction("Archive", lambda: self.archive_requested.emit(self.goal_id))
        menu.addSeparator()
        menu.addAction("Delete…", lambda: self.delete_requested.emit(self.goal_id))
        return menu

    def _update_menu(self) -> None:
        self.edit_action.setEnabled(not self._running)

    def _main_clicked(self) -> None:
        if self._is_count:
            self.tally_added.emit(self.goal_id)
        else:
            self.toggle_requested.emit(self.goal_id)

    def update_state(
        self, goal: Goal, worked: int, target: int, running_since: int | None, now: int, period_end_ts: int
    ) -> None:
        """`worked` and `target` are for the goal's current period, in its base
        unit: seconds for a time goal, items for a count goal."""
        self._is_count = goal.is_count
        progress = worked / target if target else 0.0
        running = self._running = running_since is not None
        self.edit_button.setEnabled(not running)
        self.edit_button.setToolTip("Stop the timer to edit this goal" if running else "Edit goal")
        self.pin_button.setVisible(running)

        self.name_label.setText(goal.name)
        self.period_label.setText(f"{goal.period_text} · {periods.time_left(period_end_ts, now)}")
        self.ring.set_values(progress, goal.color)
        self.undo_button.setVisible(goal.is_count)
        self.undo_button.setEnabled(goal.is_count and worked > 0)
        self.log_button.setVisible(not goal.is_count)

        if goal.is_count:
            self.time_label.setText(f"{worked} / {format_amount(goal, target)}")
            if worked >= target:
                extra = worked - target
                self.detail_label.setText(f"Goal hit · {extra} extra" if extra else "Goal hit")
            else:
                self.detail_label.setText(f"{target - worked} to go")
        else:
            self.time_label.setText(f"{format_duration(worked)} / {format_duration(target)}")
            if running:
                self.detail_label.setText(f"● Running  {format_clock(now - running_since)}")
            elif worked >= target:
                over = worked - target
                self.detail_label.setText(f"Goal hit · {format_duration(over)} over" if over >= 60 else "Goal hit")
            else:
                self.detail_label.setText(f"{format_duration(target - worked)} to go")

        self._apply_style(goal.color, running, goal.is_count)

    def _apply_style(self, color: str, running: bool, is_count: bool) -> None:
        key = (color, running, is_count)
        if key == self._style_key:
            return
        self._style_key = key
        c = QColor(color)
        toggle = style_toggle_button(self.button, c, running, is_count)
        self.undo_button.setIcon(make_icon("minus", QColor(self.palette().color(QPalette.ColorRole.WindowText))))
        self.log_button.setIcon(make_icon("check", c))
        self.pin_button.setIcon(make_icon("pin", c))
        undo = (
            "QPushButton#Undo { background: transparent; border: 1px solid rgba(127, 127, 127, 0.35);"
            " border-radius: 18px; }"
            "QPushButton#Undo:hover { background: rgba(127, 127, 127, 0.2); }"
            "QPushButton#Undo:disabled { border-color: rgba(127, 127, 127, 0.15); }"
        )
        border = f"2px solid {color}" if running else "1px solid rgba(127, 127, 127, 0.25)"
        self.setStyleSheet(
            f"#ClockCard {{ background: palette(base); border: {border}; border-radius: 12px; }}"
            + toggle
            + undo
            + "QToolButton { border: none; border-radius: 6px; background: transparent; }"
            "QToolButton:hover { background: rgba(127, 127, 127, 0.22); }"
            "QToolButton::menu-indicator { image: none; width: 0; }"
        )
