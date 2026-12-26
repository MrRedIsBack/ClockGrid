"""UI behaviour of the timers (pause, pinning, edit lock) and the goal dialog."""

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from clockgrid.db import Database
from clockgrid.ui import main_window
from clockgrid.ui.dialogs import GoalDialog


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication([])
    db = Database()
    db.add_goal("AI", "#4f8cff", 300)
    db.add_goal("LeetCode", "#f2994a", 6, kind="count", unit="problems")
    db.add_goal("Reading", "#27ae60", 60)
    w = main_window.MainWindow(db)
    w.show()
    app.processEvents()
    yield w
    w.ticker.stop()
    w.mini.close()
    w.close()
    db.close()


def start(window):
    """Run the first goal's timer as if it had been started 90 seconds ago."""
    goal = window.goals[0]
    window.db.start_timer(goal.id, now=int(time.time()) - 90)
    window.refresh()
    return window.cards[goal.id]


def running_goal(window):
    session = window.db.running_session()
    return session.goal_id if session else None


def label(button):
    return button.text().strip()


def test_pause_resume_and_stop_on_the_card(window):
    card = window.cards[window.goals[0].id]
    buttons = card.timer_buttons
    assert label(buttons.main) == "Start" and buttons.stop.isHidden()
    start(window)
    assert label(buttons.main) == "Pause" and not buttons.stop.isHidden()

    buttons.main.click()
    assert running_goal(window) is None
    assert label(buttons.main) == "Resume" and card.detail_label.text().startswith("Paused · 0:01:3")
    buttons.main.click()
    assert running_goal(window) == card.goal_id and label(buttons.main) == "Pause"

    buttons.stop.click()
    assert label(buttons.main) == "Start" and buttons.stop.isHidden()
    assert window.db.timers() == {}


def test_cards_keep_their_height_in_a_tall_window(window):
    card = window.cards[window.goals[0].id]
    heights = set()
    for height in (650, 1300):
        window.resize(1100, height)
        QApplication.processEvents()
        heights.add(card.height())
    assert len(heights) == 1


def test_pin_is_available_before_starting(window):
    card, count_card = window.cards[window.goals[0].id], window.cards[window.goals[1].id]
    assert not card.pin_button.isHidden() and count_card.pin_button.isHidden()
    card.pin_button.click()
    assert window.mini.isVisible() and not window.isVisible()
    assert window.mini.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    window.mini.buttons.main.click()
    assert running_goal(window) == card.goal_id


def test_pinned_window_shows_time_and_percentage(window):
    start(window).pin_button.click()
    assert window.mini.ring.center_text.startswith("0:01:3")
    assert window.mini.ring.sub_text == "0%"
    now = int(time.time())
    window.db.add_session(window.goals[0].id, now - 9100, now - 100)  # 2.5 of 5 hours
    window.refresh()
    assert window.mini.ring.sub_text in ("50%", "51%")


def test_unpinning_keeps_the_timer_running(window):
    start(window).pin_button.click()
    window.mini.unpin_button.click()
    assert window.isVisible() and not window.mini.isVisible()
    assert running_goal(window) == window.goals[0].id


def test_switching_timers_while_pinned(window):
    ai, _, reading = (g.id for g in window.goals)
    start(window).pin_button.click()
    mini = window.mini

    mini.next_button.click()  # skips LeetCode, which has no timer
    assert mini.goal_id == reading and mini.ring.center_text == "0:00:00"
    assert running_goal(window) == ai  # only looking doesn't switch
    assert mini.detail_label._full == "AI is still running"

    mini.buttons.main.click()
    assert running_goal(window) == reading
    mini.next_button.click()  # wraps around, and AI kept its time
    assert mini.goal_id == ai and mini.ring.center_text.startswith("0:01:3")
    assert label(mini.buttons.main) == "Resume"
    mini.prev_button.click()
    assert mini.goal_id == reading


def test_editing_is_locked_while_running(window, monkeypatch):
    opened = []

    class FakeDialog:
        def __init__(self, *args, **kwargs):
            opened.append(kwargs["goal"].name)

        def exec(self):
            return False

    monkeypatch.setattr(main_window, "GoalDialog", FakeDialog)
    card = start(window)
    other = window.cards[window.goals[1].id]
    card.menu.aboutToShow.emit()
    assert not card.edit_button.isEnabled() and not card.edit_action.isEnabled()
    assert other.edit_button.isEnabled()
    window.edit_goal(card.goal_id)
    assert opened == []

    window.stop_timer(card.goal_id)
    card.menu.aboutToShow.emit()
    assert card.edit_button.isEnabled() and card.edit_action.isEnabled()
    card.edit_button.click()
    assert opened == ["AI"]


def test_goal_dialog_values(window):
    dialog = GoalDialog(window)
    assert not dialog.ok_button.isEnabled()
    assert dialog.hours_spin.text() == "5 h"
    dialog.name_edit.setText("LeetCode")
    dialog.kind.buttons["count"].click()
    dialog.repeat.buttons["custom"].click()
    dialog.every_spin.setValue(3)
    dialog.chips[2].click()
    spec = dialog.values()
    assert (spec.kind, spec.target, spec.period_unit, spec.period_count) == ("count", 5, "week", 3)
    assert dialog.ok_button.isEnabled()


def test_dialog_options_fit_their_text(window):
    dialog = GoalDialog(window)
    dialog.show()
    QApplication.processEvents()
    for option in [*dialog.kind.buttons.values(), *dialog.repeat.buttons.values()]:
        option.click()
        assert not option.font().bold()
        assert option.width() >= option.fontMetrics().horizontalAdvance(option.text()) + 12
    dialog.close()
