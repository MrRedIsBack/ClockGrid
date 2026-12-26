"""Main window: a sidebar for navigation and the pages it switches between."""

from __future__ import annotations

import time
from datetime import date

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from clockgrid import periods
from clockgrid.db import Database, Goal, target_in_base_units
from clockgrid.ui.clock_card import CARD_MIME, CARD_WIDTH, ClockCard
from clockgrid.ui.dialogs import DEFAULT_COLORS, GoalDialog, LogTimeDialog, SessionsDialog, SettingsDialog
from clockgrid.ui.history_tab import HistoryTab
from clockgrid.ui.leaderboard_tab import LeaderboardTab
from clockgrid.ui.mini_window import MiniWindow
from clockgrid.ui.stats_tab import StatsTab
from clockgrid.ui.theme import make_icon
from clockgrid.weeks import day_bounds, format_clock, format_duration

GRID_SPACING = 16
SIDEBAR_WIDTH = 200

SIDEBAR_STYLE = """
QFrame#Sidebar { background: rgba(127, 127, 127, 0.07); border: none; border-right: 1px solid rgba(127, 127, 127, 0.25); }
#Sidebar QPushButton {
    text-align: left; padding: 8px 12px; border: none; border-radius: 8px; background: transparent;
}
#Sidebar QPushButton:hover { background: rgba(127, 127, 127, 0.15); }
#Sidebar QPushButton:checked { background: rgba(127, 127, 127, 0.25); font-weight: bold; }
"""

ADD_BUTTON_SIZE = 56
ADD_BUTTON_MARGIN = 24
ADD_BUTTON_STYLE = """
QPushButton#AddGoal {
    background: palette(base); border: 1px solid rgba(127, 127, 127, 0.35);
    border-radius: 14px;
}
QPushButton#AddGoal:hover { background: palette(alternate-base); border-color: rgba(127, 127, 127, 0.6); }
QPushButton#AddGoal:pressed { background: rgba(127, 127, 127, 0.25); }
"""


def _heading(text: str) -> QLabel:
    label = QLabel(text)
    font = label.font()
    font.setPointSizeF(font.pointSizeF() * 1.5)
    font.setBold(True)
    label.setFont(font)
    return label


class CardGrid(QWidget):
    """Holds the clock cards and accepts them being dropped in a new position."""

    def __init__(self, on_move, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._on_move = on_move  # called with (goal id, position) while a card is dragged
        self.setAcceptDrops(True)

    @staticmethod
    def _goal_id(event) -> int | None:
        mime = event.mimeData()
        return int(bytes(mime.data(CARD_MIME)).decode()) if mime.hasFormat(CARD_MIME) else None

    def dragEnterEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._goal_id(event) is not None:
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        goal_id = self._goal_id(event)
        if goal_id is not None:
            self._on_move(goal_id, event.position().toPoint())
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        if self._goal_id(event) is not None:
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()


class MainWindow(QMainWindow):
    def __init__(self, db: Database) -> None:
        super().__init__()
        self.db = db
        self.goals: list[Goal] = []
        self.cards: dict[int, ClockCard] = {}
        self._columns = 0
        self._today: date | None = None

        self.setWindowTitle("ClockGrid")
        self.resize(1100, 700)

        # ---- This week page
        self.week_label = _heading("")
        self.total_label = QLabel()
        header = QHBoxLayout()
        header.addWidget(self.week_label)
        header.addStretch(1)
        header.addWidget(self.total_label)

        self.grid_host = CardGrid(self._drag_card_to)
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(GRID_SPACING)
        # Room at the bottom to scroll the last row clear of the "+" button.
        self.grid.setContentsMargins(0, 0, 0, ADD_BUTTON_SIZE + ADD_BUTTON_MARGIN)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

        self.empty_label = QLabel(
            "No goals yet.\n\nClick + in the bottom-right corner to create your first clock,\n"
            "for example “Studying – 20 hours a week”."
        )
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setEnabled(False)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setWidget(self.grid_host)

        clocks_page = QWidget()
        layout = QVBoxLayout(clocks_page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        layout.addLayout(header)
        layout.addWidget(self.empty_label, 1)
        layout.addWidget(self.scroll, 1)

        # ---- Pages
        self.leaderboard_tab = LeaderboardTab(db)
        self.history_tab = HistoryTab(db)
        self.stats_tab = StatsTab(db)
        self.pages = QStackedWidget()
        for page in (
            clocks_page,
            self._titled("Leaderboard", self.leaderboard_tab),
            self._titled("History", self.history_tab),
            self._titled("Stats", self.stats_tab),
        ):
            self.pages.addWidget(page)
        self.pages.currentChanged.connect(self._refresh_current_tab)
        self.pages.currentChanged.connect(lambda index: self.add_button.setVisible(index == 0))

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(28, 20, 28, 20)
        content_layout.addWidget(self.pages)

        # Floating "+" in the bottom-right corner of the Goals page.
        self.add_button = QPushButton(content)
        self.add_button.setObjectName("AddGoal")
        self.add_button.setIcon(make_icon("plus", self.palette().color(QPalette.ColorRole.WindowText), 20))
        self.add_button.setIconSize(QSize(20, 20))
        self.add_button.setAccessibleName("New goal")
        self.add_button.setStyleSheet(ADD_BUTTON_STYLE)
        self.add_button.setFixedSize(ADD_BUTTON_SIZE, ADD_BUTTON_SIZE)
        self.add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_button.setToolTip("New goal (Ctrl+N)")
        self.add_button.clicked.connect(self.add_goal)
        shadow = QGraphicsDropShadowEffect(self.add_button)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(0, 0, 0, 90))
        self.add_button.setGraphicsEffect(shadow)
        self._content = content
        content.installEventFilter(self)

        central = QWidget()
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._build_sidebar())
        row.addWidget(content, 1)
        self.setCentralWidget(central)

        QShortcut(QKeySequence("Ctrl+N"), self, self.add_goal)

        self.mini = MiniWindow()
        self.mini.start_requested.connect(self.start_timer)
        self.mini.pause_requested.connect(self.pause_timer)
        self.mini.stop_requested.connect(self.stop_timer)
        self.mini.step_requested.connect(self._step_pinned)
        self.mini.unpinned.connect(self._unpin)

        self.reload_goals()
        self.ticker = QTimer(self)
        self.ticker.setInterval(1000)
        self.ticker.timeout.connect(self.refresh)
        self.ticker.start()

    # ------------------------------------------------------------- layout

    @staticmethod
    def _titled(title: str, widget: QWidget) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(_heading(title))
        layout.addWidget(widget, 1)
        return page

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(SIDEBAR_WIDTH)
        sidebar.setStyleSheet(SIDEBAR_STYLE)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(10, 16, 10, 12)
        layout.setSpacing(2)

        def button(text: str, handler=None) -> QPushButton:
            b = QPushButton(text)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            if handler:
                b.clicked.connect(handler)
            layout.addWidget(b)
            return b

        title = QLabel("ClockGrid")
        font = title.font()
        font.setPointSizeF(font.pointSizeF() * 1.2)
        font.setBold(True)
        title.setFont(font)
        title.setContentsMargins(12, 0, 0, 12)
        layout.addWidget(title)

        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        for index, text in enumerate(["Goals", "Leaderboard", "History", "Stats"]):
            b = button(text)
            b.setCheckable(True)
            self.nav.addButton(b, index)
        self.nav.button(0).setChecked(True)
        self.nav.idClicked.connect(self.pages.setCurrentIndex)

        layout.addStretch(1)
        button("Sessions", self.open_sessions)
        self.archived_menu = QMenu(self)
        self.archived_menu.aboutToShow.connect(self._fill_archived_menu)
        archived = button("Archived")
        archived.clicked.connect(
            lambda: self.archived_menu.exec(archived.mapToGlobal(archived.rect().topRight()))
        )
        button("Settings", self.open_settings)
        return sidebar

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt naming)
        if obj is self._content and event.type() == QEvent.Type.Resize:
            self.add_button.move(
                obj.width() - ADD_BUTTON_SIZE - ADD_BUTTON_MARGIN,
                obj.height() - ADD_BUTTON_SIZE - ADD_BUTTON_MARGIN,
            )
            self.add_button.raise_()
        return super().eventFilter(obj, event)

    def _fill_archived_menu(self) -> None:
        self.archived_menu.clear()
        archived = [g for g in self.db.goals(include_archived=True) if g.archived]
        if not archived:
            self.archived_menu.addAction("No archived goals").setEnabled(False)
            return
        for g in archived:
            self.archived_menu.addAction(f"Restore “{g.name}”", lambda gid=g.id: self._restore(gid))

    def _relayout(self, force: bool = False) -> None:
        available = self.scroll.viewport().width()
        columns = max(1, (available + GRID_SPACING) // (CARD_WIDTH + GRID_SPACING))
        if columns == self._columns and not force:
            return
        self._columns = columns
        while self.grid.count():
            self.grid.takeAt(0)
        for i, goal in enumerate(self.goals):
            self.grid.addWidget(self.cards[goal.id], i // columns, i % columns, Qt.AlignmentFlag.AlignTop)

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        self._relayout()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        self._relayout(force=True)

    # --------------------------------------------------------------- data

    def reload_goals(self) -> None:
        self.goals = self.db.goals()
        ids = {g.id for g in self.goals}
        for gid in list(self.cards):
            if gid not in ids:
                card = self.cards.pop(gid)
                self.grid.removeWidget(card)
                card.deleteLater()
        for g in self.goals:
            if g.id not in self.cards:
                card = ClockCard(g.id)
                card.start_requested.connect(self.start_timer)
                card.pause_requested.connect(self.pause_timer)
                card.stop_requested.connect(self.stop_timer)
                card.edit_requested.connect(self.edit_goal)
                card.archive_requested.connect(self.archive_goal)
                card.delete_requested.connect(self.delete_goal)
                card.drag_finished.connect(self._finish_card_drag)
                card.tally_added.connect(self.add_tally)
                card.tally_undone.connect(self.undo_tally)
                card.log_requested.connect(self.log_time)
                card.pin_requested.connect(self.pin_timer)
                self.cards[g.id] = card
        has_goals = bool(self.goals)
        self.empty_label.setVisible(not has_goals)
        self.scroll.setVisible(has_goals)
        self._relayout(force=True)
        self.refresh()
        self._refresh_current_tab()

    def _drag_card_to(self, goal_id: int, pos) -> None:
        """While dragging, move the card into the slot under the cursor so the
        others shift out of the way."""
        ids = [g.id for g in self.goals]
        if goal_id not in ids:
            return
        target = next(
            (i for i, gid in enumerate(ids) if self.cards[gid].geometry().contains(pos)),
            None,
        )
        if target is None:  # empty space after the last card
            last = self.cards[ids[-1]].geometry()
            if pos.y() > last.bottom() or (pos.y() >= last.top() and pos.x() > last.right()):
                target = len(ids) - 1
        source = ids.index(goal_id)
        if target is None or target == source:
            return
        self.goals.insert(target, self.goals.pop(source))
        self._relayout(force=True)

    def _finish_card_drag(self, dropped: bool) -> None:
        if dropped:
            self.db.reorder_goals([g.id for g in self.goals])
        self.reload_goals()  # also restores the saved order if the drag was cancelled

    def _refresh_current_tab(self) -> None:
        """Leaderboard, History and Stats are recalculated when shown or after data changes,
        not every second."""
        page = {1: self.leaderboard_tab, 2: self.history_tab, 3: self.stats_tab}.get(self.pages.currentIndex())
        if page:
            page.refresh()

    def refresh(self) -> None:
        now = int(time.time())
        today = date.today()
        if today != self._today:  # first run or a new day: record targets for any new periods
            self.db.snapshot_current(today)
            self._today = today

        timers = self.db.timers(now)
        running_goal = next((g for g in self.goals if g.id in timers and timers[g.id].running), None)
        progress_cache: dict[tuple[date, date], dict[int, int]] = {}
        week_worked = week_target = 0  # weekly timed goals only; hours, days and counts don't add up
        for goal in self.goals:
            start = self.db.period_start_for(goal, today)
            end = self.db.period_end_for(goal, start)
            if (start, end) not in progress_cache:
                progress_cache[(start, end)] = self.db.progress_between(*day_bounds(start, end), now)
            target = target_in_base_units(goal, self.db.target_for_period(goal.id, start))
            worked = progress_cache[(start, end)].get(goal.id, 0)
            if not goal.is_count and (goal.period_unit, goal.period_count) == (periods.WEEK, 1):
                week_worked += worked
                week_target += target
            timer = timers.get(goal.id)
            self.cards[goal.id].update_state(goal, worked, target, timer, now, day_bounds(start, end)[1])
            if goal.id == self.mini.goal_id:
                other = running_goal.name if running_goal and running_goal.id != goal.id else None
                self.mini.update_state(goal, worked, target, timer, other, len(self._time_goal_ids()) > 1)

        self.week_label.setText(f"Today · {today:%A}, {today:%B} {today.day}")
        self.total_label.setText(
            f"Weekly time goals: {format_duration(week_worked)} / {format_duration(week_target)}"
            if week_target
            else ""
        )

        if running_goal:
            self.setWindowTitle(f"▶ {running_goal.name} {format_clock(timers[running_goal.id].elapsed)} – ClockGrid")
        else:
            self.setWindowTitle("ClockGrid")

    # ------------------------------------------------------------ actions

    def start_timer(self, goal_id: int) -> None:
        """Start or resume a goal's timer, pausing whichever was running."""
        self.db.start_timer(goal_id)
        self.refresh()

    def pause_timer(self) -> None:
        self.db.pause_timer()
        self.refresh()

    def stop_timer(self, goal_id: int) -> None:
        self.db.stop_timer(goal_id=goal_id)
        self.refresh()

    def pin_timer(self, goal_id: int) -> None:
        """Swap the main window for a small timer that stays on top."""
        self.mini.open_for(goal_id, near=self)
        self.refresh()
        self.hide()

    def _time_goal_ids(self) -> list[int]:
        return [g.id for g in self.goals if not g.is_count]

    def _step_pinned(self, step: int) -> None:
        """Show the next or previous timer in the pinned window, in card order."""
        ids = self._time_goal_ids()
        if self.mini.goal_id in ids:
            self.mini.goal_id = ids[(ids.index(self.mini.goal_id) + step) % len(ids)]
            self.refresh()

    def _unpin(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()
        self._refresh_current_tab()

    def add_tally(self, goal_id: int) -> None:
        self.db.add_tally(goal_id)
        self.refresh()

    def log_time(self, goal_id: int) -> None:
        """Add a session for time done without the timer, e.g. after an event."""
        goal = self.db.goal(goal_id)
        if goal is None:
            return
        start = self.db.period_start_for(goal)
        end = self.db.period_end_for(goal, start)
        target = target_in_base_units(goal, self.db.target_for_period(goal.id, start))
        worked = self.db.progress_between(*day_bounds(start, end)).get(goal.id, 0)
        dlg = LogTimeDialog(self, goal, remaining=max(0, target - worked))
        if dlg.exec():
            self.db.add_session(goal.id, *dlg.values())
            self.refresh()
            self._refresh_current_tab()

    def undo_tally(self, goal_id: int) -> None:
        goal = self.db.goal(goal_id)
        if goal:
            start = self.db.period_start_for(goal)
            self.db.undo_tally(goal_id, start, self.db.period_end_for(goal, start))
        self.refresh()

    def add_goal(self) -> None:
        count = len(self.db.goals(include_archived=True))
        dlg = GoalDialog(self, default_color=DEFAULT_COLORS[count % len(DEFAULT_COLORS)])
        if dlg.exec():
            spec = dlg.values()
            self.db.add_goal(
                spec.name,
                spec.color,
                spec.target,
                kind=spec.kind,
                unit=spec.unit,
                period_unit=spec.period_unit,
                period_count=spec.period_count,
            )
            self.reload_goals()

    def edit_goal(self, goal_id: int) -> None:
        goal = self.db.goal(goal_id)
        running = self.db.running_session()
        if goal is None or (running and running.goal_id == goal_id):
            return  # a goal can't be edited while its timer is running
        dlg = GoalDialog(self, goal=goal)
        if dlg.exec():
            spec = dlg.values()
            self.db.update_goal(
                goal_id,
                name=spec.name,
                color=spec.color,
                target_minutes=spec.target,
                unit=spec.unit if goal.is_count else None,
            )
            self.reload_goals()

    def archive_goal(self, goal_id: int) -> None:
        goal = self.db.goal(goal_id)
        if goal is None:
            return
        answer = QMessageBox.question(
            self,
            "Archive goal",
            f"Archive “{goal.name}”?\n\nIt will be hidden from the grid but its history is kept. "
            "You can restore it from the Archived menu.",
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.db.set_archived(goal_id, True)
            self.reload_goals()

    def _restore(self, goal_id: int) -> None:
        self.db.set_archived(goal_id, False)
        self.reload_goals()

    def delete_goal(self, goal_id: int) -> None:
        goal = self.db.goal(goal_id)
        if goal is None:
            return
        history = (
            f"{self.db.tally_count(goal_id)} logged {goal.unit or 'items'}"
            if goal.is_count
            else f"{self.db.session_count(goal_id)} session(s)"
        )
        answer = QMessageBox.warning(
            self,
            "Delete goal",
            f"Permanently delete “{goal.name}” and its {history}?\n\n"
            "This can't be undone. Use Archive instead to keep the history.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.db.delete_goal(goal_id)
            self.reload_goals()

    def open_sessions(self) -> None:
        SessionsDialog(self.db, self).exec()
        self.refresh()
        self._refresh_current_tab()

    def open_settings(self) -> None:
        dlg = SettingsDialog(self, self.db.week_start_day)
        if dlg.exec():
            self.db.week_start_day = dlg.week_start_day()
            self._today = None  # weekly periods moved: record targets for them
            self.refresh()
            self._refresh_current_tab()
