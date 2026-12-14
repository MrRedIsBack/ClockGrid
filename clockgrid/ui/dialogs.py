"""Dialogs: add/edit goal, add/edit session, the sessions list and settings."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import timedelta

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QColorDialog,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from clockgrid import periods
from clockgrid.db import COUNT, TIME, Database, Goal, Session
from clockgrid.ui.clock_card import ProgressRing
from clockgrid.weeks import WEEKDAY_NAMES, format_duration, format_week_range, week_bounds

DEFAULT_COLORS = ["#4f8cff", "#f2994a", "#27ae60", "#bb6bd9", "#eb5757", "#2d9cdb", "#f2c94c", "#6fcf97"]
DATETIME_FORMAT = "ddd d MMM yyyy   HH:mm"


def _buttons(dialog: QDialog, ok_handler) -> QDialogButtonBox:
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    box.accepted.connect(ok_handler)
    box.rejected.connect(dialog.reject)
    return box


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

GOAL_DIALOG_STYLE = """
QPushButton#Chip, QPushButton#Kind {
    border: 1px solid rgba(127, 127, 127, 0.35); border-radius: 12px;
    padding: 3px 12px; background: transparent;
}
QPushButton#Kind { padding: 6px 16px; border-radius: 14px; }
QPushButton#Chip:hover, QPushButton#Kind:hover { background: rgba(127, 127, 127, 0.18); }
QPushButton#Kind:checked { background: rgba(127, 127, 127, 0.32); border-color: palette(text); font-weight: bold; }
QPushButton#Kind:disabled { color: palette(text); }
"""


def _section(text: str) -> QLabel:
    label = QLabel(text)
    font = label.font()
    font.setBold(True)
    label.setFont(font)
    return label


def _chip(text: str, object_name: str = "Chip") -> QPushButton:
    chip = QPushButton(text)
    chip.setObjectName(object_name)
    chip.setCursor(Qt.CursorShape.PointingHandCursor)
    return chip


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
    The kind is chosen when creating a goal and can't be changed afterwards.
    """

    def __init__(
        self, parent: QWidget | None = None, goal: Goal | None = None, default_color: str = DEFAULT_COLORS[0]
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Edit goal" if goal else "New goal")
        self.setMinimumWidth(580)
        self.setStyleSheet(GOAL_DIALOG_STYLE)
        self.color = QColor(goal.color if goal else default_color)

        title = QLabel("Edit goal" if goal else "New goal")
        title_font = title.font()
        title_font.setPointSizeF(title_font.pointSizeF() * 1.5)
        title_font.setBold(True)
        title.setFont(title_font)
        subtitle = QLabel("What do you want to get done, and how often?")
        subtitle.setEnabled(False)

        # Live preview of the clock
        self.preview = ProgressRing()
        self.preview.setFixedSize(160, 160)
        self.preview_name = QLabel()
        self.preview_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_name.setWordWrap(True)
        self.preview_name.setFixedWidth(160)
        preview_font = self.preview_name.font()
        preview_font.setBold(True)
        self.preview_name.setFont(preview_font)
        preview = QVBoxLayout()
        preview.addWidget(self.preview)
        preview.addWidget(self.preview_name)
        preview.addStretch(1)

        # Kind: time or count
        self.time_kind = _chip("Time", "Kind")
        self.count_kind = _chip("Count", "Kind")
        self.time_kind.setToolTip("Track hours, e.g. 5 hours of studying a week")
        self.count_kind.setToolTip("Track a number of things, e.g. 6 LeetCode problems a week")
        self.kind_group = QButtonGroup(self)
        for button in (self.time_kind, self.count_kind):
            button.setCheckable(True)
            self.kind_group.addButton(button)
        is_count = bool(goal and goal.is_count)
        (self.count_kind if is_count else self.time_kind).setChecked(True)
        if goal:  # a goal's kind is fixed once it has history
            self.time_kind.setEnabled(False)
            self.count_kind.setEnabled(False)
        kind_row = QHBoxLayout()
        kind_row.setSpacing(6)
        kind_row.addWidget(self.time_kind)
        kind_row.addWidget(self.count_kind)
        kind_row.addStretch(1)

        # How often the target resets: daily, weekly, monthly or a custom length
        self.repeat_group = QButtonGroup(self)
        repeat_row = QHBoxLayout()
        repeat_row.setSpacing(6)
        self.repeat_buttons: dict[str, QPushButton] = {}
        for key, text in [(periods.DAY, "Daily"), (periods.WEEK, "Weekly"), (periods.MONTH, "Monthly"), ("custom", "Custom")]:
            button = _chip(text, "Kind")
            button.setCheckable(True)
            self.repeat_group.addButton(button)
            self.repeat_buttons[key] = button
            repeat_row.addWidget(button)
        repeat_row.addStretch(1)
        self.every_spin = QSpinBox()
        self.every_spin.setRange(1, 365)
        self.every_spin.setMinimumHeight(30)
        self.every_unit = QComboBox()
        for unit in periods.UNITS:
            self.every_unit.addItem(f"{unit}s", unit)
        self.every_unit.setMinimumHeight(30)
        self.custom_row = QWidget()
        custom_layout = QHBoxLayout(self.custom_row)
        custom_layout.setContentsMargins(0, 0, 0, 0)
        custom_layout.addWidget(QLabel("Every"))
        custom_layout.addWidget(self.every_spin)
        custom_layout.addWidget(self.every_unit)
        custom_layout.addStretch(1)
        unit, count = (goal.period_unit, goal.period_count) if goal else (periods.WEEK, 1)
        self.every_spin.setValue(count if count > 1 else 2)
        self.every_unit.setCurrentIndex(self.every_unit.findData(unit))
        self.repeat_buttons[unit if count == 1 else "custom"].setChecked(True)
        if goal:  # changing the period would muddle the goal's history
            for button in self.repeat_buttons.values():
                button.setEnabled(False)
            self.every_spin.setEnabled(False)
            self.every_unit.setEnabled(False)

        # Name
        self.name_edit = QLineEdit(goal.name if goal else "")
        self.name_edit.setMaxLength(60)
        self.name_edit.setMinimumHeight(32)

        # Weekly target: hours for time goals...
        self.hours_spin = QDoubleSpinBox()
        self.hours_spin.setRange(0.25, 9999)
        self.hours_spin.setSingleStep(0.5)
        self.hours_spin.setDecimals(2)
        self.hours_spin.setSuffix(" h")
        self.hours_spin.setMinimumHeight(32)
        self.hours_spin.setMinimumWidth(110)
        self.hours_spin.setValue(goal.target_minutes / 60 if goal and not goal.is_count else 5)
        self.hours_per_day = QLabel()
        self.hours_per_day.setEnabled(False)
        hours_row = QHBoxLayout()
        hours_row.addWidget(self.hours_spin)
        hours_row.addWidget(self.hours_per_day)
        hours_row.addStretch(1)
        hour_presets = QHBoxLayout()
        hour_presets.setSpacing(6)
        self.hour_chips = [_chip("") for _ in HOUR_PRESETS[periods.WEEK]]
        for chip in self.hour_chips:
            chip.clicked.connect(lambda _=False, c=chip: self.hours_spin.setValue(c.property("value")))
            hour_presets.addWidget(chip)
        hour_presets.addStretch(1)
        time_page = QWidget()
        time_layout = QVBoxLayout(time_page)
        time_layout.setContentsMargins(0, 0, 0, 0)
        time_layout.setSpacing(6)
        time_layout.addLayout(hours_row)
        time_layout.addLayout(hour_presets)

        # ...or a number of items for count goals
        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, 999)
        self.count_spin.setMinimumHeight(32)
        self.count_spin.setMinimumWidth(80)
        self.count_spin.setValue(goal.target_minutes if goal and goal.is_count else 5)
        self.unit_edit = QLineEdit(goal.unit if goal and goal.is_count else "")
        self.unit_edit.setPlaceholderText("problems")
        self.unit_edit.setMaxLength(24)
        self.unit_edit.setMinimumHeight(32)
        self.count_per_day = QLabel()
        self.count_per_day.setEnabled(False)
        count_row = QHBoxLayout()
        count_row.addWidget(self.count_spin)
        count_row.addWidget(self.unit_edit, 1)
        count_row.addWidget(self.count_per_day)
        count_presets = QHBoxLayout()
        count_presets.setSpacing(6)
        self.count_chips = [_chip("") for _ in COUNT_PRESETS[periods.WEEK]]
        for chip in self.count_chips:
            chip.clicked.connect(lambda _=False, c=chip: self.count_spin.setValue(c.property("value")))
            count_presets.addWidget(chip)
        count_presets.addStretch(1)
        count_page = QWidget()
        count_layout = QVBoxLayout(count_page)
        count_layout.setContentsMargins(0, 0, 0, 0)
        count_layout.setSpacing(6)
        count_layout.addLayout(count_row)
        count_layout.addLayout(count_presets)

        self.target_pages = QStackedWidget()
        self.target_pages.addWidget(time_page)
        self.target_pages.addWidget(count_page)

        # Colour swatches, plus a custom colour picker
        self.swatches = QButtonGroup(self)
        self.swatches.setExclusive(True)
        swatch_row = QHBoxLayout()
        swatch_row.setSpacing(8)
        for color in DEFAULT_COLORS:
            swatch = self._swatch(color)
            swatch.clicked.connect(lambda _=False, c=color: self._set_color(QColor(c)))
            self.swatches.addButton(swatch)
            swatch_row.addWidget(swatch)
        self.custom_swatch = self._swatch(None)
        self.custom_swatch.setText("…")
        self.custom_swatch.setToolTip("Pick a custom colour")
        self.custom_swatch.clicked.connect(self._pick_custom)
        self.swatches.addButton(self.custom_swatch)
        swatch_row.addWidget(self.custom_swatch)
        swatch_row.addStretch(1)
        self._check_current_swatch()

        fields = QVBoxLayout()
        fields.setSpacing(6)
        fields.addWidget(_section("Type"))
        fields.addLayout(kind_row)
        fields.addSpacing(10)
        fields.addWidget(_section("Name"))
        fields.addWidget(self.name_edit)
        fields.addSpacing(10)
        fields.addWidget(_section("Repeats"))
        fields.addLayout(repeat_row)
        fields.addWidget(self.custom_row)
        fields.addSpacing(10)
        self.target_title = _section("Target")
        fields.addWidget(self.target_title)
        fields.addWidget(self.target_pages)
        fields.addSpacing(10)
        fields.addWidget(_section("Colour"))
        fields.addLayout(swatch_row)
        fields.addStretch(1)

        body = QHBoxLayout()
        body.setSpacing(24)
        body.addLayout(preview)
        body.addLayout(fields, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.ok_button = buttons.addButton(
            "Save changes" if goal else "Create goal", QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.ok_button.setDefault(True)
        self.ok_button.setMinimumHeight(32)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 18)
        layout.setSpacing(6)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(14)
        layout.addLayout(body)
        if goal:
            note = QLabel(
                "A new target applies from the current period on; past periods keep their old target. "
                "The type and how often it repeats can't be changed."
            )
            note.setWordWrap(True)
            note.setEnabled(False)
            layout.addWidget(note)
        layout.addSpacing(10)
        layout.addWidget(buttons)

        self.kind_group.buttonClicked.connect(self._update)
        self.name_edit.textChanged.connect(self._update)
        self.hours_spin.valueChanged.connect(self._update)
        self.count_spin.valueChanged.connect(self._update)
        self.unit_edit.textChanged.connect(self._update)
        self.repeat_group.buttonClicked.connect(self._update)
        self.every_spin.valueChanged.connect(self._update)
        self.every_unit.currentIndexChanged.connect(self._update)
        self.name_edit.setFocus()
        self._update()

    @property
    def is_count(self) -> bool:
        return self.count_kind.isChecked()

    @property
    def period(self) -> tuple[str, int]:
        """(unit, count) of the chosen repeat, e.g. ("week", 1) or ("day", 3)."""
        if self.repeat_buttons["custom"].isChecked():
            return self.every_unit.currentData(), self.every_spin.value()
        for unit in periods.UNITS:
            if self.repeat_buttons[unit].isChecked():
                return unit, 1
        return periods.WEEK, 1

    @staticmethod
    def _swatch(color: str | None) -> QPushButton:
        button = QPushButton()
        button.setCheckable(True)
        button.setFixedSize(28, 28)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        GoalDialog._paint_swatch(button, color)
        return button

    @staticmethod
    def _paint_swatch(button: QPushButton, color: str | None) -> None:
        fill = color or "transparent"
        border = "rgba(127, 127, 127, 0.5)" if color is None else fill
        button.setStyleSheet(
            f"QPushButton {{ background: {fill}; border: 2px solid {border}; border-radius: 14px; }}"
            "QPushButton:checked { border: 3px solid palette(text); }"
        )

    def _check_current_swatch(self) -> None:
        for button, color in zip(self.swatches.buttons(), DEFAULT_COLORS):
            if QColor(color) == self.color:
                button.setChecked(True)
                return
        self._paint_swatch(self.custom_swatch, self.color.name())
        self.custom_swatch.setText("")
        self.custom_swatch.setChecked(True)

    def _set_color(self, color: QColor) -> None:
        self.color = color
        self._update()

    def _pick_custom(self) -> None:
        color = QColorDialog.getColor(self.color, self, "Goal colour")
        if color.isValid():
            self._paint_swatch(self.custom_swatch, color.name())
            self.custom_swatch.setText("")
            self._set_color(color)
        self._check_current_swatch()

    def _update(self, *_args) -> None:
        name = self.name_edit.text().strip()
        unit, count = self.period
        days = periods.approx_days(unit, count)
        per = periods.per(unit, count)
        self.custom_row.setVisible(self.repeat_buttons["custom"].isChecked())
        self.target_title.setText(f"Target {per}")
        # Presets scale with the period: e.g. 15m-3h for daily goals, 5h-80h for monthly ones.
        preset_unit = unit if count == 1 else (periods.MONTH if days >= 28 else periods.WEEK if days >= 7 else periods.DAY)
        for chip, hours in zip(self.hour_chips, HOUR_PRESETS[preset_unit]):
            chip.setProperty("value", hours)
            chip.setText(format_duration(round(hours * 3600)))
        for chip, n in zip(self.count_chips, COUNT_PRESETS[preset_unit]):
            chip.setProperty("value", n)
            chip.setText(str(n))
        self.target_pages.setCurrentIndex(1 if self.is_count else 0)
        if self.is_count:
            self.name_edit.setPlaceholderText("e.g. LeetCode")
            n = self.count_spin.value()
            item = self.unit_edit.text().strip()
            self.preview.center_text = str(n)
            self.preview_name.setText(f"{name or 'Your goal'}\n{n} {item or 'items'} {per}")
            per_day = n / days
            self.count_per_day.setText(
                "" if days <= 1 else f"≈ {per_day:.1f} a day" if per_day < 10 else f"≈ {round(per_day)} a day"
            )
        else:
            self.name_edit.setPlaceholderText("e.g. C++ (learncpp.com)")
            hours = self.hours_spin.value()
            self.preview.center_text = format_duration(round(hours * 3600))
            self.preview_name.setText(f"{name or 'Your goal'}\n{per}")
            self.hours_per_day.setText("" if days <= 1 else f"≈ {format_duration(round(hours * 3600 / days))} a day")
        self.preview.set_values(0.65, self.color.name())
        self.ok_button.setEnabled(bool(name))
        self.ok_button.setStyleSheet(
            f"QPushButton {{ background: {self.color.name()}; color: white; border: none;"
            " border-radius: 6px; padding: 6px 18px; font-weight: bold; }"
            "QPushButton:disabled { background: rgba(127, 127, 127, 0.3); color: rgba(255, 255, 255, 0.6); }"
        )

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
        self.setMinimumWidth(440)
        self.setStyleSheet(GOAL_DIALOG_STYLE)
        self.goal = goal

        title = QLabel(f"Log time · {goal.name}")
        title_font = title.font()
        title_font.setPointSizeF(title_font.pointSizeF() * 1.3)
        title_font.setBold(True)
        title.setFont(title_font)
        subtitle = QLabel("Add time you spent without running the timer.")
        subtitle.setEnabled(False)

        self.hours = QSpinBox()
        self.hours.setRange(0, 99)
        self.hours.setSuffix(" h")
        self.minutes = QSpinBox()
        self.minutes.setRange(0, 59)
        self.minutes.setSingleStep(5)
        self.minutes.setSuffix(" min")
        for spin in (self.hours, self.minutes):
            spin.setMinimumHeight(32)
            spin.setMinimumWidth(90)
        duration_row = QHBoxLayout()
        duration_row.addWidget(self.hours)
        duration_row.addWidget(self.minutes)
        duration_row.addStretch(1)

        presets = QHBoxLayout()
        presets.setSpacing(6)
        for seconds in self.PRESETS:
            chip = _chip(format_duration(seconds))
            chip.clicked.connect(lambda _=False, s=seconds: self._set_seconds(s))
            presets.addWidget(chip)
        if remaining >= 60:
            rest = _chip(f"Rest of target · {format_duration(remaining)}")
            rest.setToolTip("Log exactly what's left to hit this period's target")
            rest.clicked.connect(lambda: self._set_seconds(remaining))
            presets.addWidget(rest)
        presets.addStretch(1)

        now = int(time.time()) // 60 * 60
        self.end_edit = QDateTimeEdit(QDateTime.fromSecsSinceEpoch(now))
        self.end_edit.setCalendarPopup(True)
        self.end_edit.setDisplayFormat(DATETIME_FORMAT)
        self.end_edit.setMaximumDateTime(QDateTime.fromSecsSinceEpoch(now + 60))
        self.end_edit.setMinimumHeight(32)
        self.span_label = QLabel()
        self.span_label.setEnabled(False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 18)
        layout.setSpacing(6)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(12)
        layout.addWidget(_section("How long"))
        layout.addLayout(duration_row)
        layout.addLayout(presets)
        layout.addSpacing(10)
        layout.addWidget(_section("Finished at"))
        layout.addWidget(self.end_edit)
        layout.addWidget(self.span_label)
        layout.addSpacing(10)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.ok_button = buttons.addButton("Log", QDialogButtonBox.ButtonRole.AcceptRole)
        self.ok_button.setDefault(True)
        self.ok_button.setMinimumHeight(32)
        self.ok_button.setStyleSheet(
            f"QPushButton {{ background: {goal.color}; color: white; border: none;"
            " border-radius: 6px; padding: 6px 18px; font-weight: bold; }"
            "QPushButton:disabled { background: rgba(127, 127, 127, 0.3); color: rgba(255, 255, 255, 0.6); }"
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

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
        self.setMinimumWidth(380)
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

        form = QFormLayout()
        form.addRow("Goal", self.goal_combo)
        form.addRow("Start", self.start_edit)
        if self.running:
            form.addRow("End", QLabel("Still running – stop the timer to set an end time."))
        else:
            form.addRow("End", self.end_edit)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(_buttons(self, self._accept))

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
        self.resize(640, 460)

        prev_btn = QPushButton("◀")
        next_btn = QPushButton("▶")
        this_btn = QPushButton("This week")
        for b in (prev_btn, next_btn):
            b.setFixedWidth(36)
        prev_btn.clicked.connect(lambda: self._shift(-7))
        next_btn.clicked.connect(lambda: self._shift(7))
        this_btn.clicked.connect(self._this_week)
        self.week_label = QLabel()
        self.week_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        font = self.week_label.font()
        font.setBold(True)
        self.week_label.setFont(font)

        nav = QHBoxLayout()
        nav.addWidget(prev_btn)
        nav.addWidget(self.week_label, 1)
        nav.addWidget(next_btn)
        nav.addWidget(this_btn)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Goal", "Start", "End", "Duration"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.doubleClicked.connect(self._edit)

        add_btn = QPushButton("Add…")
        edit_btn = QPushButton("Edit…")
        delete_btn = QPushButton("Delete")
        close_btn = QPushButton("Close")
        add_btn.clicked.connect(self._add)
        edit_btn.clicked.connect(self._edit)
        delete_btn.clicked.connect(self._delete)
        close_btn.clicked.connect(self.accept)
        self.total_label = QLabel()

        buttons = QHBoxLayout()
        buttons.addWidget(add_btn)
        buttons.addWidget(edit_btn)
        buttons.addWidget(delete_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.total_label)
        buttons.addStretch(1)
        buttons.addWidget(close_btn)

        layout = QVBoxLayout(self)
        layout.addLayout(nav)
        layout.addWidget(self.table)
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
            end = "running" if s.running else QDateTime.fromSecsSinceEpoch(s.end_ts).toString(DATETIME_FORMAT)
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
        self.setMinimumWidth(320)
        self.week_combo = QComboBox()
        self.week_combo.addItems(WEEKDAY_NAMES)
        self.week_combo.setCurrentIndex(week_start_day)

        form = QFormLayout()
        form.addRow("Week starts on", self.week_combo)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(_buttons(self, self.accept))

    def week_start_day(self) -> int:
        return self.week_combo.currentIndex()
