"""UI behaviour of the running timer: pinning it on top and locking edits."""

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from clockgrid.db import Database
from clockgrid.ui import main_window


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication([])
    db = Database()
    db.add_goal("AI", "#4f8cff", 300)
    db.add_goal("LeetCode", "#f2994a", 6, kind="count", unit="problems")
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


def test_pin_button_only_shows_while_running(window):
    card, count_card = (window.cards[g.id] for g in window.goals)
    assert card.pin_button.isHidden() and count_card.pin_button.isHidden()
    start(window)
    assert not card.pin_button.isHidden() and count_card.pin_button.isHidden()


def test_pinning_swaps_windows_and_back(window):
    card = start(window)
    card.pin_button.click()
    assert window.mini.isVisible() and not window.isVisible()
    assert window.mini.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert window.mini.ring.center_text.startswith("0:01:3")

    window.mini.back_button.click()
    assert window.isVisible() and not window.mini.isVisible()
    assert window.db.running_session() is not None  # unpinning doesn't stop the timer


def test_stop_and_start_from_the_pinned_window(window):
    start(window).pin_button.click()
    window.mini.button.click()
    assert window.db.running_session() is None
    assert window.mini.isVisible() and window.mini.button.text().strip() == "Start"
    window.mini.button.click()
    assert window.db.running_session().goal_id == window.goals[0].id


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

    window.toggle_timer(card.goal_id)
    card.menu.aboutToShow.emit()
    assert card.edit_button.isEnabled() and card.edit_action.isEnabled()
    card.edit_button.click()
    assert opened == ["AI"]
