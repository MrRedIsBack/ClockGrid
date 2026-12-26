"""Dialogs: add/edit goal, add/edit session, the sessions list and settings."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import timedelta

from PySide6.QtCore import QDateTime, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QButtonGroup,
    QColorDialog,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from clockgrid import periods
from clockgrid.db import COUNT, TIME, Database, Goal, Session
from clockgrid.ui.clock_card import ProgressRing
from clockgrid.ui.theme import ACCENT, make_icon, solid_style
from clockgrid.weeks import WEEKDAY_NAMES, format_duration, format_week_range, week_bounds

DEFAULT_COLORS = ["#4f8cff", "#f2994a", "#27ae60", "#bb6bd9", "#eb5757", "#2d9cdb", "#f2c94c", "#6fcf97"]
DATETIME_FORMAT = "ddd d MMM yyyy   HH:mm"
FIELD_HEIGHT = 34

# One-click targets, suited to how often the goal repeats.
HOUR_PRESETS = {
    periods.DAY: [0.25, 0.5, 1, 2, 3],
    periods.WEEK: [1, 3, 5, 10, 20],
    periods.MONTH: [5, 10, 20, 40, 80],
}
COUNT_PRESETS = {
    periods.DAY: [1, 2, 3, 5, 10],
    periods.WEEK: [1, 3, 5, 7, 10],
    periods.MONTH: [1, 2, 4, 10, 20],
}

# The checked segment keeps the normal font weight: bold text is wider than
# the space the button reserved for it and would be cut off.
DIALOG_STYLE = """
QFrame#Panel { background: palette(base); border-radius: 12px; }
QFrame#Segmented { background: rgba(127, 127, 127, 0.13); border-radius: 9px; }
QFrame#Segmented QPushButton { border: none; border-radius: 7px; background: transparent; padding: 0 6px; }
QFrame#Segmented QPushButton:hover { background: rgba(127, 127, 127, 0.14); }
QFrame#Segmented QPushButton:checked { background: rgba(127, 127, 127, 0.38); }
QPushButton#Chip {
    border: 1px solid rgba(127, 127, 127, 0.35); border-radius: 13px; padding: 0 10px; background: transparent;
}
QPushButton#Chip:hover { background: rgba(127, 127, 127, 0.18); }
QPushButton#Secondary { background: rgba(127, 127, 127, 0.16); border: none; border-radius: 8px; padding: 0 14px; }
QPushButton#Secondary:hover { background: rgba(127, 127, 127, 0.28); }
"""


def _section(text: str) -> QLabel:
    label = QLabel(text)
    font = label.font()
    font.setBold(True)
    label.setFont(font)
    return label


def _muted(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setEnabled(False)
    return label


def _chip(text: str = "") -> QPushButton:
    chip = QPushButton(text)
    chip.setObjectName("Chip")
    chip.setFixedHeight(26)
    chip.setCursor(Qt.CursorShape.PointingHandCursor)
    return chip


def _secondary(text: str) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName("Secondary")
    button.setFixedHeight(FIELD_HEIGHT)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def _dialog_layout(dialog: QDialog, title: str, subtitle: str = "") -> QVBoxLayout:
    """The margins, heading and style shared by every dialog."""
    dialog.setStyleSheet(DIALOG_STYLE)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(24, 20, 24, 20)
    layout.setSpacing(6)
    heading = QLabel(title)
    font = heading.font()
    font.setPointSizeF(font.pointSizeF() * 1.5)
    font.setBold(True)
    heading.setFont(font)
    layout.addWidget(heading)
    if subtitle:
        layout.addWidget(_muted(subtitle))
    layout.addSpacing(14)
    return layout


def _add_footer(dialog: QDialog, layout: QVBoxLayout, text: str, color: str = ACCENT) -> QPushButton:
    """Add the confirm and Cancel buttons; returns the confirm button."""
    ok = QPushButton(text)
    ok.setFixedHeight(FIELD_HEIGHT)
    ok.setMinimumWidth(110)
    ok.setCursor(Qt.CursorShape.PointingHandCursor)
    ok.setStyleSheet(solid_style("QPushButton", color, 8))
    ok.setDefault(True)
    cancel = _secondary("Cancel")
    cancel.setMinimumWidth(90)
    cancel.setAutoDefault(False)
    cancel.clicked.connect(dialog.reject)
    row = QHBoxLayout()
    row.setSpacing(8)
    row.addStretch(1)
    row.addWidget(ok)
    row.addWidget(cancel)
    layout.addSpacing(16)
    layout.addLayout(row)
    return ok


class Segmented(QFrame):
    """A row of equally wide options where exactly one is chosen."""

    changed = Signal()

    def __init__(self, options: list[tuple[str, str]], chosen: str) -> None:
        super().__init__()
        self.setObjectName("Segmented")
        self.buttons: dict[str, QPushButton] = {}
        group = QButtonGroup(self)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        for key, text in options:
            button = QPushButton(text)
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setFixedHeight(28)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            group.addButton(button)
            layout.addWidget(button, 1)
            self.buttons[key] = button
        widest = max(b.sizeHint().width() for b in self.buttons.values())
        for button in self.buttons.values():
            button.setMinimumWidth(widest)
        self.buttons[chosen].setChecked(True)
        group.buttonClicked.connect(lambda _button: self.changed.emit())

    def value(self) -> str:
        return next(key for key, button in self.buttons.items() if button.isChecked())


class Swatch(QAbstractButton):
    """A round colour choice; the chosen one has a ring around it."""

    SIZE = 30

    def __init__(self, color: str | None) -> None:
        super().__init__()
        self.color = color  # None shows a "+", for picking a custom colour
        self.setCheckable(True)
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect())
        if self.color is None:
            p.setPen(QPen(QColor(127, 127, 127), 1))
            p.drawEllipse(area.adjusted(4, 4, -4, -4))
            ink = self.palette().color(QPalette.ColorRole.WindowText)
            make_icon("plus", ink, 10).paint(p, self.rect().adjusted(10, 10, -10, -10))
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self.color))
            p.drawEllipse(area.adjusted(4, 4, -4, -4))
        if self.isChecked() or self.hasFocus():
            ring = QColor(self.palette().color(QPalette.ColorRole.WindowText))
            ring.setAlpha(255 if self.isChecked() else 110)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(ring, 2))
            p.drawEllipse(area.adjusted(1, 1, -1, -1))
        p.end()


class HoursSpinBox(QDoubleSpinBox):
    """Shows "5 h" and "2.5 h" rather than "5.00 h" and "2.50 h"."""

    def textFromValue(self, value: float) -> str:  # noqa: N802 (Qt naming)
        text = super().textFromValue(value)
        point = self.locale().decimalPoint()
        return text.rstrip("0").rstrip(point) if point in text else text


@dataclass(frozen=True)
class GoalSpec:
    """What the goal dialog returns. `target` is minutes for a time goal and
    items for a count goal, per period."""

    name: str
    color: str
    target: int
    kind: str
    unit: str
    period_unit: str
    period_count: int


class GoalDialog(QDialog):
    """Create or edit a goal, with a live preview of its clock.

    A goal is either timed ("5 hours a week") or counted ("6 problems a week").
    The kind and how often it repeats are chosen when creating a goal and
    can't be changed afterwards, so that its history stays meaningful.
    """

    def __init__(
        self, parent: QWidget | None = None, goal: Goal | None = None, default_color: str = DEFAULT_COLORS[0]
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit goal" if goal else "New goal")
        self.color = QColor(goal.color if goal else default_color)
        if goal:
            subtitle = f"{'Count' if goal.is_count else 'Time'} goal · {goal.period_text}"
        else:
            subtitle = "What do you want to get done, and how often?"
        layout = _dialog_layout(self, self.windowTitle(), subtitle)

        # Live preview of the clock
        self.preview = ProgressRing()
        self.preview.setFixedSize(150, 150)
        self.preview_name = _section("")
        self.preview_detail = _muted()
        for label in (self.preview_name, self.preview_detail):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setWordWrap(True)
            label.setFixedWidth(150)
        panel = QFrame()
        panel.setObjectName("Panel")
        preview = QVBoxLayout(panel)
        preview.setContentsMargins(20, 20, 20, 20)
        preview.setSpacing(4)
        preview.addStretch(1)
        preview.addWidget(self.preview)
        preview.addSpacing(8)
        preview.addWidget(self.preview_name)
        preview.addWidget(self.preview_detail)
        preview.addStretch(1)

        self.kind = Segmented([(TIME, "Time"), (COUNT, "Count")], goal.kind if goal else TIME)
        self.kind.buttons[TIME].setToolTip("Track hours, e.g. 5 hours of studying a week")
        self.kind.buttons[COUNT].setToolTip("Track a number of things, e.g. 6 LeetCode problems a week")

        self.name_edit = QLineEdit(goal.name if goal else "")
        self.name_edit.setMaxLength(60)
        self.name_edit.setFixedHeight(FIELD_HEIGHT)

        # How often the target resets: daily, weekly, monthly or a custom length
        unit, count = (goal.period_unit, goal.period_count) if goal else (periods.WEEK, 1)
        self.repeat = Segmented(
            [(periods.DAY, "Daily"), (periods.WEEK, "Weekly"), (periods.MONTH, "Monthly"), ("custom", "Custom")],
            unit if count == 1 else "custom",
        )
        self.every_spin = QSpinBox()
        self.every_spin.setRange(1, 365)
        self.every_spin.setValue(count if count > 1 else 2)
        self.every_unit = QComboBox()
        for option in periods.UNITS:
            self.every_unit.addItem(f"{option}s", option)
        self.every_unit.setCurrentIndex(self.every_unit.findData(unit))
        self.custom_row = QWidget()
        custom_layout = QHBoxLayout(self.custom_row)
        custom_layout.setContentsMargins(0, 2, 0, 0)
        custom_layout.setSpacing(8)
        custom_layout.addWidget(QLabel("Every"))
        for field in (self.every_spin, self.every_unit):
            field.setFixedHeight(FIELD_HEIGHT)
            custom_layout.addWidget(field, 1)

        # Target: hours for time goals...
        self.hours_spin = HoursSpinBox()
        self.hours_spin.setRange(0.25, 9999)
        self.hours_spin.setSingleStep(0.5)
        self.hours_spin.setDecimals(2)
        self.hours_spin.setSuffix(" h")
        self.hours_spin.setValue(goal.target_minutes / 60 if goal and not goal.is_count else 5)
        # ...or a number of items for count goals
        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, 999)
        self.count_spin.setValue(goal.target_minutes if goal and goal.is_count else 5)
        self.unit_edit = QLineEdit(goal.unit if goal and goal.is_count else "")
        self.unit_edit.setPlaceholderText("problems")
        self.unit_edit.setMaxLength(24)
        for field in (self.hours_spin, self.count_spin, self.unit_edit):
            field.setFixedHeight(FIELD_HEIGHT)
        for field in (self.hours_spin, self.count_spin):
            field.setFixedWidth(120)
        self.per_day = _muted()
        target_row = QHBoxLayout()
        target_row.setSpacing(8)
        target_row.addWidget(self.hours_spin)
        target_row.addWidget(self.count_spin)
        target_row.addWidget(self.unit_edit, 1)
        target_row.addWidget(self.per_day)
        self.target_spacer = QWidget()  # keeps the hint beside the hours field
        target_row.addWidget(self.target_spacer, 1)

        self.chips = [_chip() for _ in HOUR_PRESETS[periods.WEEK]]
        chip_row = QHBoxLayout()
        chip_row.setSpacing(6)
        for chip in self.chips:
            chip.setAutoDefault(False)
            chip.clicked.connect(lambda _=False, c=chip: self._target_field().setValue(c.property("value")))
            chip_row.addWidget(chip, 1)

        # Colour swatches, plus a custom colour picker
        self.swatches = QButtonGroup(self)
        swatch_row = QHBoxLayout()
        swatch_row.setSpacing(6)
        for color in DEFAULT_COLORS:
            swatch = Swatch(color)
            swatch.clicked.connect(lambda _=False, c=color: self._set_color(QColor(c)))
            self.swatches.addButton(swatch)
            swatch_row.addWidget(swatch)
        self.custom_swatch = Swatch(None)
        self.custom_swatch.setToolTip("Pick a custom colour")
        self.custom_swatch.setAccessibleName("Pick a custom colour")
        self.custom_swatch.clicked.connect(self._pick_custom)
        self.swatches.addButton(self.custom_swatch)
        swatch_row.addWidget(self.custom_swatch)
        swatch_row.addStretch(1)
        self._check_current_swatch()

        fields = QVBoxLayout()
        fields.setSpacing(6)
        if not goal:
            fields.addWidget(_section("Type"))
            fields.addWidget(self.kind)
            fields.addSpacing(10)
        fields.addWidget(_section("Name"))
        fields.addWidget(self.name_edit)
        fields.addSpacing(10)
        if not goal:
            fields.addWidget(_section("Repeats"))
            fields.addWidget(self.repeat)
            fields.addWidget(self.custom_row)
            fields.addSpacing(10)
        self.target_title = _section("Target")
        fields.addWidget(self.target_title)
        fields.addLayout(target_row)
        fields.addLayout(chip_row)
        fields.addSpacing(10)
        fields.addWidget(_section("Colour"))
        fields.addLayout(swatch_row)
        if goal:
            fields.addSpacing(8)
            note = _muted("A new target applies from the current period on. Past results keep the old one.")
            note.setWordWrap(True)
            fields.addWidget(note)
        fields.addStretch(1)

        body = QHBoxLayout()
        body.setSpacing(24)
        body.addWidget(panel)
        body.addLayout(fields, 1)
        layout.addLayout(body)
        self.ok_button = _add_footer(self, layout, "Save changes" if goal else "Create goal")
        self.ok_button.clicked.connect(self.accept)
        self.setMinimumWidth(580)

        self.kind.changed.connect(self._update)
        self.repeat.changed.connect(self._update)
        self.name_edit.textChanged.connect(self._update)
        self.unit_edit.textChanged.connect(self._update)
        for spin in (self.hours_spin, self.count_spin, self.every_spin):
            spin.valueChanged.connect(self._update)
        self.every_unit.currentIndexChanged.connect(self._update)
        self.name_edit.setFocus()
        self._update()

    @property
    def is_count(self) -> bool:
        return self.kind.value() == COUNT

    @property
    def period(self) -> tuple[str, int]:
        """(unit, count) of the chosen repeat, e.g. ("week", 1) or ("day", 3)."""
        chosen = self.repeat.value()
        return (self.every_unit.currentData(), self.every_spin.value()) if chosen == "custom" else (chosen, 1)

    def _target_field(self) -> QSpinBox | QDoubleSpinBox:
        return self.count_spin if self.is_count else self.hours_spin

    def _check_current_swatch(self) -> None:
        for button in self.swatches.buttons():
            if button is not self.custom_swatch and QColor(button.color) == self.color:
                button.setChecked(True)
                return
        self.custom_swatch.color = self.color.name()
        self.custom_swatch.setChecked(True)
        self.custom_swatch.update()

    def _set_color(self, color: QColor) -> None:
        self.color = color
        self._update()

    def _pick_custom(self) -> None:
        color = QColorDialog.getColor(self.color, self, "Goal colour")
        if color.isValid():
            self._set_color(color)
        self._check_current_swatch()

    def _update(self, *_args) -> None:
        name = self.name_edit.text().strip()
        unit, count = self.period
        days = periods.approx_days(unit, count)
        per = periods.per(unit, count)
        self.custom_row.setVisible(self.repeat.value() == "custom")
        self.target_title.setText(f"{periods.describe(unit, count)} target" if count == 1 else f"Target {per}")

        for field in (self.count_spin, self.unit_edit):
            field.setVisible(self.is_count)
        self.hours_spin.setVisible(not self.is_count)
        self.target_spacer.setVisible(not self.is_count)

        # Presets scale with the period: e.g. 15m-3h for daily goals, 5h-80h for monthly ones.
        preset_unit = unit if count == 1 else (periods.MONTH if days >= 28 else periods.WEEK if days >= 7 else periods.DAY)
        for chip, value in zip(self.chips, (COUNT_PRESETS if self.is_count else HOUR_PRESETS)[preset_unit]):
            chip.setProperty("value", value)
            chip.setText(str(value) if self.is_count else format_duration(round(value * 3600)))

        if self.is_count:
            self.name_edit.setPlaceholderText("e.g. LeetCode")
            n = self.count_spin.value()
            self.preview.center_text = str(n)
            self.preview_detail.setText(f"{n} {self.unit_edit.text().strip() or 'items'} {per}")
            hint = f"≈ {n / days:.1f} a day" if n / days < 10 else f"≈ {round(n / days)} a day"
        else:
            self.name_edit.setPlaceholderText("e.g. C++ (learncpp.com)")
            seconds = round(self.hours_spin.value() * 3600)
            self.preview.center_text = format_duration(seconds)
            self.preview_detail.setText(f"{format_duration(seconds)} {per}")
            hint = f"≈ {format_duration(round(seconds / days))} a day"
        self.per_day.setText("" if days <= 1 else hint)
        self.preview_name.setText(name or "Your goal")
        self.preview.set_values(0.65, self.color.name())
        self.ok_button.setEnabled(bool(name))
        self.ok_button.setStyleSheet(solid_style("QPushButton", self.color, 8))
        if self.isVisible():  # grow or shrink when the custom row comes and goes
            self.layout().activate()
            self.resize(self.width(), self.layout().totalSizeHint().height())

    def values(self) -> GoalSpec:
        name = self.name_edit.text().strip()
        period_unit, period_count = self.period
        if self.is_count:
            unit = self.unit_edit.text().strip() or "items"
            return GoalSpec(name, self.color.name(), self.count_spin.value(), COUNT, unit, period_unit, period_count)
        return GoalSpec(
            name, self.color.name(), round(self.hours_spin.value() * 60), TIME, "", period_unit, period_count
        )


class LogTimeDialog(QDialog):
    """Log time for a goal without the timer, e.g. "I did 2h of networking tonight"."""

    PRESETS = [15 * 60, 30 * 60, 60 * 60, 2 * 60 * 60]

    def __init__(self, parent: QWidget | None, goal: Goal, remaining: int) -> None:
        """`remaining` is how many seconds are left on the goal's current target."""
        super().__init__(parent)
        self.setWindowTitle("Log time")
        self.goal = goal
        layout = _dialog_layout(self, "Log time", f"Add time to {goal.name} without running the timer.")

        self.hours = QSpinBox()
        self.hours.setRange(0, 99)
        self.hours.setSuffix(" h")
        self.minutes = QSpinBox()
        self.minutes.setRange(0, 59)
        self.minutes.setSingleStep(5)
        self.minutes.setSuffix(" min")
        duration_row = QHBoxLayout()
        duration_row.setSpacing(8)
        for spin in (self.hours, self.minutes):
            spin.setFixedHeight(FIELD_HEIGHT)
            duration_row.addWidget(spin, 1)

        presets = QHBoxLayout()
        presets.setSpacing(6)
        amounts = [(format_duration(seconds), seconds) for seconds in self.PRESETS]
        if remaining >= 60:
            amounts.append((f"Rest of target · {format_duration(remaining)}", remaining))
        for text, seconds in amounts:
            chip = _chip(text)
            chip.setAutoDefault(False)
            chip.clicked.connect(lambda _=False, s=seconds: self._set_seconds(s))
            presets.addWidget(chip, 1)

        now = int(time.time()) // 60 * 60
        self.end_edit = QDateTimeEdit(QDateTime.fromSecsSinceEpoch(now))
        self.end_edit.setCalendarPopup(True)
        self.end_edit.setDisplayFormat(DATETIME_FORMAT)
        self.end_edit.setMaximumDateTime(QDateTime.fromSecsSinceEpoch(now + 60))
        self.end_edit.setFixedHeight(FIELD_HEIGHT)
        self.span_label = _muted()

        layout.addWidget(_section("How long"))
        layout.addLayout(duration_row)
        layout.addLayout(presets)
        layout.addSpacing(10)
        layout.addWidget(_section("Finished at"))
        layout.addWidget(self.end_edit)
        layout.addWidget(self.span_label)
        self.ok_button = _add_footer(self, layout, "Log", goal.color)
        self.ok_button.clicked.connect(self.accept)
        self.setMinimumWidth(440)

        for spin in (self.hours, self.minutes):
            spin.valueChanged.connect(self._update)
        self.end_edit.dateTimeChanged.connect(self._update)
        self._set_seconds(remaining if 60 <= remaining <= 12 * 3600 else 3600)
        self.hours.setFocus()

    def seconds(self) -> int:
        return self.hours.value() * 3600 + self.minutes.value() * 60

    def _set_seconds(self, seconds: int) -> None:
        minutes = max(1, round(seconds / 60))
        self.hours.setValue(minutes // 60)
        self.minutes.setValue(minutes % 60)
        self._update()

    def _update(self, *_args) -> None:
        seconds = self.seconds()
        start, end = self.values()
        self.ok_button.setEnabled(seconds >= 60)
        self.ok_button.setText(f"Log {format_duration(seconds)}" if seconds >= 60 else "Log")
        self.span_label.setText(
            f"From {QDateTime.fromSecsSinceEpoch(start).toString(DATETIME_FORMAT)}"
            f" to {QDateTime.fromSecsSinceEpoch(end).toString('HH:mm')}"
            if seconds >= 60
            else "Enter at least a minute."
        )

    def values(self) -> tuple[int, int]:
        """(start, end) timestamps of the session to add."""
        end = self.end_edit.dateTime().toSecsSinceEpoch()
        return end - self.seconds(), end


class SessionDialog(QDialog):
    """Add a session by hand, or edit an existing one."""

    def __init__(
        self,
        parent: QWidget | None,
        goals: list[Goal],
        session: Session | None = None,
        default_start: int | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit session" if session else "Add session")
        self.setMinimumWidth(400)
        layout = _dialog_layout(self, self.windowTitle())
        self.running = session is not None and session.running

        self.goal_combo = QComboBox()
        for g in goals:
            self.goal_combo.addItem(g.name + ("  (archived)" if g.archived else ""), g.id)
        if session:
            self.goal_combo.setCurrentIndex(max(0, self.goal_combo.findData(session.goal_id)))

        now = int(time.time()) // 60 * 60
        if session:
            start, end = session.start_ts, session.end_ts or now
        else:
            start = default_start if default_start is not None else now - 3600
            end = start + 3600

        self.start_edit = self._datetime_edit(start)
        self.end_edit = self._datetime_edit(end)

        end_field = _muted("Still running. Stop the timer to set an end time.") if self.running else self.end_edit
        for i, (text, field) in enumerate([("Goal", self.goal_combo), ("Start", self.start_edit), ("End", end_field)]):
            if i:
                layout.addSpacing(10)
            field.setFixedHeight(FIELD_HEIGHT)
            layout.addWidget(_section(text))
            layout.addWidget(field)
        _add_footer(self, layout, "Save changes" if session else "Add session").clicked.connect(self._accept)

    @staticmethod
    def _datetime_edit(ts: int) -> QDateTimeEdit:
        edit = QDateTimeEdit(QDateTime.fromSecsSinceEpoch(ts))
        edit.setCalendarPopup(True)
        edit.setDisplayFormat(DATETIME_FORMAT)
        return edit

    def _accept(self) -> None:
        if self.goal_combo.currentData() is None:
            QMessageBox.warning(self, "No goal", "Create a goal first.")
            return
        start, end = self._timestamps()
        if end is not None and end <= start:
            QMessageBox.warning(self, "Invalid times", "The end time must be after the start time.")
            return
        if end is None and start > time.time():
            QMessageBox.warning(self, "Invalid time", "A running session can't start in the future.")
            return
        self.accept()

    def _timestamps(self) -> tuple[int, int | None]:
        start = self.start_edit.dateTime().toSecsSinceEpoch()
        end = None if self.running else self.end_edit.dateTime().toSecsSinceEpoch()
        return start, end

    def values(self) -> tuple[int, int, int | None]:
        start, end = self._timestamps()
        return self.goal_combo.currentData(), start, end


class SessionsDialog(QDialog):
    """Browse, add, edit and delete sessions, one week at a time."""

    def __init__(self, db: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.week = db.current_week_start()
        self.setWindowTitle("Sessions")
        layout = _dialog_layout(self, "Sessions")
        self.resize(700, 540)

        prev_btn, next_btn, this_btn = _secondary(""), _secondary(""), _secondary("This week")
        ink = self.palette().color(QPalette.ColorRole.WindowText)
        for b, kind, text in ((prev_btn, "left", "Previous week"), (next_btn, "right", "Next week")):
            b.setFixedWidth(FIELD_HEIGHT)
            b.setIcon(make_icon(kind, ink, 12))
            b.setIconSize(QSize(12, 12))
            b.setToolTip(text)
            b.setAccessibleName(text)
        prev_btn.clicked.connect(lambda: self._shift(-7))
        next_btn.clicked.connect(lambda: self._shift(7))
        this_btn.clicked.connect(self._this_week)
        self.week_label = QLabel()
        font = self.week_label.font()
        font.setBold(True)
        self.week_label.setFont(font)

        nav = QHBoxLayout()
        nav.setSpacing(8)
        nav.addWidget(self.week_label, 1)
        nav.addWidget(this_btn)
        nav.addWidget(prev_btn)
        nav.addWidget(next_btn)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Goal", "Start", "End", "Duration"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.doubleClicked.connect(self._edit)

        add_btn, edit_btn = _secondary("Add…"), _secondary("Edit…")
        delete_btn, close_btn = _secondary("Delete"), _secondary("Close")
        for b in (prev_btn, next_btn, this_btn, add_btn, edit_btn, delete_btn):
            b.setAutoDefault(False)
        add_btn.clicked.connect(self._add)
        edit_btn.clicked.connect(self._edit)
        delete_btn.clicked.connect(self._delete)
        close_btn.clicked.connect(self.accept)
        self.total_label = _muted()

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(add_btn)
        buttons.addWidget(edit_btn)
        buttons.addWidget(delete_btn)
        buttons.addSpacing(8)
        buttons.addWidget(self.total_label)
        buttons.addStretch(1)
        buttons.addWidget(close_btn)

        layout.addLayout(nav)
        layout.addSpacing(6)
        layout.addWidget(self.table)
        layout.addSpacing(8)
        layout.addLayout(buttons)
        self._load()

    def _shift(self, days: int) -> None:
        self.week += timedelta(days=days)
        self._load()

    def _this_week(self) -> None:
        self.week = self.db.current_week_start()
        self._load()

    def _load(self) -> None:
        now = int(time.time())
        self.week_label.setText(format_week_range(self.week))
        names = {g.id: g.name for g in self.db.goals(include_archived=True)}
        ws, we = week_bounds(self.week)
        sessions = self.db.sessions_between(ws, we, now)
        self.table.setRowCount(len(sessions))
        total = 0
        for row, s in enumerate(sessions):
            duration = s.duration(now)
            total += duration
            start = QDateTime.fromSecsSinceEpoch(s.start_ts).toString(DATETIME_FORMAT)
            end = "Running" if s.running else QDateTime.fromSecsSinceEpoch(s.end_ts).toString(DATETIME_FORMAT)
            cells = [names.get(s.goal_id, "?"), start, end, format_duration(duration)]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, s.id)
                self.table.setItem(row, col, item)
        self.total_label.setText(f"{len(sessions)} sessions · {format_duration(total)}")

    def _selected(self) -> Session | None:
        items = self.table.selectedItems()
        if not items:
            return None
        return self.db.session(items[0].data(Qt.ItemDataRole.UserRole))

    def _goals_for(self, session: Session | None) -> list[Goal]:
        goals = [g for g in self.db.goals() if not g.is_count]  # sessions are for timed goals
        if session and all(g.id != session.goal_id for g in goals):
            archived = self.db.goal(session.goal_id)
            if archived:
                goals.append(archived)
        return goals

    def _add(self) -> None:
        goals = self._goals_for(None)
        if not goals:
            QMessageBox.information(self, "No goals", "Create a goal first.")
            return
        # Default to an hour ending now if viewing this week, otherwise noon of the week's first day.
        ws, we = week_bounds(self.week)
        now = int(time.time()) // 60 * 60
        default_start = now - 3600 if ws <= now < we else ws + 12 * 3600
        dlg = SessionDialog(self, goals, default_start=default_start)
        if dlg.exec():
            goal_id, start, end = dlg.values()
            self.db.add_session(goal_id, start, end)
            self._load()

    def _edit(self) -> None:
        session = self._selected()
        if session is None:
            return
        dlg = SessionDialog(self, self._goals_for(session), session=session)
        if dlg.exec():
            goal_id, start, end = dlg.values()
            self.db.update_session(session.id, goal_id=goal_id, start_ts=start, end_ts=end)
            self._load()

    def _delete(self) -> None:
        session = self._selected()
        if session is None:
            return
        answer = QMessageBox.question(self, "Delete session", "Delete this session? This can't be undone.")
        if answer == QMessageBox.StandardButton.Yes:
            self.db.delete_session(session.id)
            self._load()


class SettingsDialog(QDialog):
    def __init__(self, parent: QWidget | None, week_start_day: int) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(340)
        layout = _dialog_layout(self, "Settings")
        self.week_combo = QComboBox()
        self.week_combo.addItems(WEEKDAY_NAMES)
        self.week_combo.setCurrentIndex(week_start_day)

        self.week_combo.setFixedHeight(FIELD_HEIGHT)
        layout.addWidget(_section("Week starts on"))
        layout.addWidget(self.week_combo)
        _add_footer(self, layout, "Save").clicked.connect(self.accept)

    def week_start_day(self) -> int:
        return self.week_combo.currentIndex()
