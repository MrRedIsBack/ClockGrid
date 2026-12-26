"""Shared look: icons, button styles and the timer buttons."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

ACCENT = "#4f8cff"
CONTROL_HEIGHT = 36

# Glyphs in Windows' own icon font.
GLYPHS = {
    "play": 0xF5B0,
    "pause": 0xF8AE,
    "stop": 0xEE95,
    "edit": 0xE70F,
    "more": 0xE712,
    "check": 0xE73E,
    "plus": 0xE710,
    "minus": 0xE738,
    "pin": 0xE718,
    "unpin": 0xE77A,
    "left": 0xE76B,
    "right": 0xE76C,
}


@lru_cache(maxsize=1)
def _icon_font() -> str:
    """Windows 11's icon font, or the Windows 10 one with the same glyphs."""
    fluent = "Segoe Fluent Icons"
    return fluent if fluent in QFontDatabase.families() else "Segoe MDL2 Assets"


def make_icon(kind: str, color: QColor | str, size: int = 16) -> QIcon:
    icon = QIcon()
    faded = QColor(color)
    faded.setAlphaF(faded.alphaF() * 0.35)
    for mode, ink in ((QIcon.Mode.Normal, QColor(color)), (QIcon.Mode.Disabled, faded)):
        scale = 3  # stays sharp on high-DPI screens
        pix = QPixmap(size * scale, size * scale)
        pix.setDevicePixelRatio(scale)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        font = QFont(_icon_font())
        font.setPixelSize(size)
        p.setFont(font)
        p.setPen(ink)
        p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, chr(GLYPHS[kind]))
        p.end()
        icon.addPixmap(pix, mode)
    return icon


def text_on(color: QColor | str) -> str:
    """Black or white, whichever reads better on the given background."""
    c = QColor(color)
    luminance = 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()
    return "#1a1a1a" if luminance > 165 else "#ffffff"


def solid_style(selector: str, color: QColor | str, radius: int) -> str:
    c = QColor(color)
    return (
        f"{selector} {{ background: {c.name()}; color: {text_on(c)}; border: 1px solid {c.name()};"
        f" border-radius: {radius}px; font-weight: bold; padding: 0 14px; }}"
        f"{selector}:hover {{ background: {c.lighter(110).name()}; }}"
        f"{selector}:pressed {{ background: {c.darker(112).name()}; }}"
        f"{selector}:disabled {{ background: rgba(127, 127, 127, 0.22); border-color: transparent;"
        " color: rgba(127, 127, 127, 0.9); }"
    )


def tinted_style(selector: str, color: QColor | str) -> str:
    c = QColor(color)
    rgb = f"{c.red()}, {c.green()}, {c.blue()}"
    return (
        f"{selector} {{ background: rgba({rgb}, 0.14); color: palette(text); padding: 0;"
        f" border: 1px solid rgba({rgb}, 0.55); border-radius: {CONTROL_HEIGHT // 2}px; font-weight: bold; }}"
        f"{selector}:hover {{ background: rgba({rgb}, 0.26); }}"
        f"{selector}:pressed {{ background: rgba({rgb}, 0.36); }}"
    )


def round_button(tooltip: str) -> QPushButton:
    """A circular, icon-only button."""
    button = QPushButton()
    button.setFixedSize(CONTROL_HEIGHT, CONTROL_HEIGHT)
    button.setIconSize(QSize(16, 16))
    button.setToolTip(tooltip)
    button.setAccessibleName(tooltip)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setStyleSheet(
        "QPushButton { background: transparent; border: 1px solid rgba(127, 127, 127, 0.35);"
        f" border-radius: {CONTROL_HEIGHT // 2}px; padding: 0; }}"
        "QPushButton:hover { background: rgba(127, 127, 127, 0.2); }"
        "QPushButton:disabled { border-color: rgba(127, 127, 127, 0.15); }"
    )
    return button


class TimerButtons(QWidget):
    """Start; or Pause and Stop while running; or Resume and Stop while paused."""

    started = Signal()  # start or resume
    paused = Signal()
    stopped = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state: tuple | None = None
        self._running = False
        self.main = QPushButton()
        self.main.setObjectName("Main")
        self.stop = QPushButton(" Stop")
        self.stop.setObjectName("Stop")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        for button in (self.main, self.stop):
            button.setFixedHeight(CONTROL_HEIGHT)
            button.setMinimumWidth(40)
            button.setIconSize(QSize(12, 12))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            layout.addWidget(button, 1)
        self.main.clicked.connect(lambda: (self.paused if self._running else self.started).emit())
        self.stop.clicked.connect(self.stopped)

    def set_state(self, color: str, running: bool, paused: bool) -> None:
        self._running = running
        if (color, running, paused) == self._state:
            return
        self._state = (color, running, paused)
        self.stop.setVisible(running or paused)
        self.stop.setIcon(make_icon("stop", color, 12))
        self.main.setText(" Pause" if running else " Resume" if paused else " Start")
        self.main.setIcon(make_icon("pause" if running else "play", text_on(color) if running else color, 12))
        main = solid_style("#Main", color, CONTROL_HEIGHT // 2) if running else tinted_style("#Main", color)
        self.setStyleSheet(main + "#Main { padding: 0; }" + tinted_style("#Stop", color))
