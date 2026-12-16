"""Tests for what to notify about (core/events.py)."""

import pytest

from coding_agent_status_bar.core import events
from coding_agent_status_bar.core.apps import APPS_BY_KEY
from coding_agent_status_bar.core.events import ATTENTION, DONE, Event, EventTracker
from coding_agent_status_bar.core.models import Agent, SessionStatus, Tool

CLAUDE = APPS_BY_KEY["claude"]


def session(sid="s", status="BUSY", approval=False, question=False, folder="project", **kwargs):
    return Agent(
        id=sid, title="secret title", dir=folder, full_dir=f"/private/{folder}",
        status=getattr(SessionStatus, status), has_pending_ask_user=question,
        ask_user_title="secret question" if question else "",
        tools=[Tool("secret tool", permission_pending=True)] if approval else [], **kwargs,
    )


def busy(**kwargs):
    return session(**kwargs)


def asks(at, **kwargs):
    return session(**{"approval": True, **kwargs}, asked=at)


def done(at, **kwargs):
    return session(status="IDLE", finished=at, **kwargs)


@pytest.fixture
def follow():
    """Feeds one reading after another to a tracker that has started. Returns the kinds."""
    tracker = EventTracker()
    tracker.update([])

    def update(*readings):
        return [
            [event.kind for event in tracker.update([(CLAUDE, s) for s in reading])]
            for reading in readings
        ]
    return update


def test_a_turn_reports_each_thing_once(follow):
    assert follow(
        [busy()], [asks(1)], [asks(1)], [asks(1)], [busy()], [done(2)], [done(2)], [],
    ) == [[], [ATTENTION], [], [], [], [DONE], [], []]


def test_the_same_wait_is_never_repeated(follow):
    """Whether it's cleared for a while or missing from a reading."""
    assert follow([asks(1)], [busy()], [asks(1)], [], [asks(1)]) == [[ATTENTION], [], [], [], []]


def test_the_same_finish_is_never_repeated(follow):
    assert follow([done(1)], [], [done(1)]) == [[DONE], [], []]


def test_a_new_request_right_after_an_answer_is_reported(follow):
    """Nothing in between is seen when both happen between two readings."""
    assert follow([asks(1)], [asks(2)], [asks(2)]) == [[ATTENTION], [ATTENTION], []]


def test_a_turn_too_short_to_see_is_reported(follow):
    assert follow([done(1)], [done(2)]) == [[DONE], [DONE]]


def test_a_clock_set_back_hides_nothing(follow):
    assert follow([asks(9)], [busy()], [asks(5)]) == [[ATTENTION], [], [ATTENTION]]


def test_what_was_there_at_the_start_is_not_reported():
    tracker = EventTracker()
    first = [(CLAUDE, asks(1, sid="a")), (CLAUDE, done(1, sid="b"))]
    assert tracker.update(first) == []
    assert tracker.update(first) == []
    new = tracker.update([(CLAUDE, asks(2, sid="a")), (CLAUDE, done(2, sid="b"))])
    assert [event.kind for event in new] == [ATTENTION, DONE]


def test_sessions_and_apps_are_separate():
    tracker = EventTracker()
    tracker.update([])
    codex = APPS_BY_KEY["codex"]
    found = tracker.update([(CLAUDE, asks(1)), (codex, asks(1)), (CLAUDE, asks(1, sid="t"))])
    assert [event.id for event in found] == ["claude:s", "codex:s", "claude:t"]


def test_without_times_changes_are_compared(follow):
    """An OpenCode plugin loaded before an update doesn't send them."""
    assert follow(
        [busy()], [asks(0)], [asks(0)], [busy()], [asks(0)], [busy()], [done(0)], [done(0)],
    ) == [[], [ATTENTION], [], [], [ATTENTION], [], [DONE], []]


def test_sub_agents_report_only_that_they_need_you(follow):
    child = {"parent_id": "root"}
    assert follow([busy(**child)], [done(1, **child)], [asks(2, **child)]) == [[], [], [ATTENTION]]


def test_memory_is_limited(monkeypatch):
    monkeypatch.setattr(events, "MAX_SESSIONS", 2)
    tracker = EventTracker()
    tracker.update([])
    for sid in "abc":
        tracker.update([(CLAUDE, asks(1, sid="stays")), (CLAUDE, asks(1, sid=sid))])
    assert len(tracker._seen) == 2
    # The session that's still there is never the one forgotten.
    assert tracker.update([(CLAUDE, asks(1, sid="stays"))]) == []


@pytest.mark.parametrize("kind,agent,text", [
    (ATTENTION, asks(1), "Waiting for your approval in project"),
    (ATTENTION, session(question=True), "Waiting for your answer in project"),
    (ATTENTION, asks(1, question=True), "Needs your attention in project"),
    (DONE, done(1), "Done in project"),
    (DONE, done(1, folder=""), "Done"),
])
def test_text_names_only_the_project_folder(kind, agent, text):
    event = Event(CLAUDE, agent, kind)
    assert event.text == text and event.app.name == "Claude Code"
    assert "secret" not in event.text and "/private" not in event.text
