"""Tests for sending notifications (ui/notifications.py), with a stand-in for macOS's notification
center: the real one needs the built app, and would ask you for permission."""

import threading
from unittest.mock import MagicMock

import Foundation
import pytest
from PyObjCTools import AppHelper

from coding_agent_status_bar.core.apps import APPS_BY_KEY
from coding_agent_status_bar.core.events import DONE, Event
from coding_agent_status_bar.core.models import Agent, SessionStatus
from coding_agent_status_bar.ui import notifications
from coding_agent_status_bar.ui.notifications import (
    ALLOWED, DENIED, NOT_ASKED, UNAVAILABLE, Notifier,
)

EVENT = Event(
    APPS_BY_KEY["claude"],
    Agent(id="s", title="secret", dir="project", full_dir="/private/project",
          status=SessionStatus.IDLE),
    DONE,
)


@pytest.fixture
def center(monkeypatch):
    """The notification center; set `status` to what macOS says about permission."""
    center = MagicMock(status=0)
    center.getNotificationSettingsWithCompletionHandler_.side_effect = lambda done: done(
        MagicMock(authorizationStatus=lambda: center.status)
    )
    framework = MagicMock()
    framework["UNUserNotificationCenter"].currentNotificationCenter.return_value = center
    items = {name: MagicMock() for name in (
        "UNUserNotificationCenter", "UNMutableNotificationContent", "UNNotificationRequest",
    )}
    items["UNUserNotificationCenter"].currentNotificationCenter.return_value = center
    center.items = items
    monkeypatch.setattr(notifications, "own_app_path", lambda: "/Apps/Status.app")
    monkeypatch.setattr(notifications, "load_framework", lambda: items)
    monkeypatch.setattr(notifications, "error", MagicMock())
    return center


def test_does_nothing_outside_the_built_app(monkeypatch):
    """macOS stops a process that asks for its notification center without being an app."""
    monkeypatch.setattr(notifications, "load_framework", MagicMock(side_effect=AssertionError))
    notifier = Notifier(MagicMock())
    assert notifier.permission == UNAVAILABLE
    notifier.ask()
    notifier.check()
    notifier.send(EVENT)


def test_unavailable_when_the_framework_fails(center, monkeypatch):
    monkeypatch.setattr(notifications, "load_framework", MagicMock(side_effect=ImportError("gone")))
    notifier = Notifier(MagicMock())
    assert notifier.permission == UNAVAILABLE
    notifications.error.assert_called_once()
    notifier.send(EVENT)


@pytest.mark.parametrize("status,permission", [
    (0, NOT_ASKED), (1, DENIED), (2, ALLOWED), (3, ALLOWED),
])
def test_permission_follows_macos(center, status, permission):
    notifier = Notifier(MagicMock())
    assert notifier.permission == NOT_ASKED
    center.requestAuthorizationWithOptions_completionHandler_.assert_not_called()
    center.status = status
    notifier.check()
    assert notifier.permission == permission


def test_answer_to_the_question_is_shown_right_away(center):
    notifier = Notifier(MagicMock())
    notifier.ask()
    [options, answered] = center.requestAuthorizationWithOptions_completionHandler_.call_args.args
    assert options == 4  # Alerts, no sound
    center.status = 1
    answered(False, None)
    assert notifier.permission == DENIED


def test_sends_the_app_and_the_folder_only(center):
    notifier = Notifier(MagicMock())
    notifier.send(EVENT)
    content = center.items["UNMutableNotificationContent"].alloc.return_value.init.return_value
    content.setTitle_.assert_called_once_with("Claude Code")
    content.setBody_.assert_called_once_with("Done in project")
    assert "secret" not in str(content.mock_calls) and "/private" not in str(content.mock_calls)
    make = center.items["UNNotificationRequest"].requestWithIdentifier_content_trigger_
    make.assert_called_once_with("claude:s", content, None)
    assert center.addNotificationRequest_withCompletionHandler_.call_args.args[0] is make.return_value


@pytest.mark.parametrize("permission,logged", [(ALLOWED, True), (DENIED, False)])
def test_failing_to_send_is_logged_unless_you_denied_it(center, permission, logged):
    notifier = Notifier(MagicMock())
    notifier.permission = permission
    notifier.send(EVENT)
    report = center.addNotificationRequest_withCompletionHandler_.call_args.args[1]
    report(None)
    notifications.error.assert_not_called()
    report(MagicMock())
    assert notifications.error.called is logged


def click(center, event_id="claude:s"):
    """Click a notification the way macOS reports it. Returns the completion handler."""
    delegate = center.setDelegate_.call_args.args[0]
    response, done = MagicMock(), MagicMock()
    response.notification().request().identifier.return_value = event_id
    delegate.userNotificationCenter_didReceiveNotificationResponse_withCompletionHandler_(
        None, response, done
    )
    return done


def test_delegate_shows_notifications_and_passes_on_clicks(center, monkeypatch):
    later = []
    monkeypatch.setattr(AppHelper, "callAfter", lambda *call: later.append(call))
    clicked = MagicMock()
    Notifier(clicked)
    delegate = center.setDelegate_.call_args.args[0]
    done = MagicMock()
    delegate.userNotificationCenter_willPresentNotification_withCompletionHandler_(None, None, done)
    done.assert_called_once_with(8 | 16)

    done = click(center)
    # macOS hears back at once; the click itself waits for the main thread.
    done.assert_called_once_with()
    clicked.assert_not_called()
    [(function, *arguments)] = later
    function(*arguments)
    clicked.assert_called_once_with("claude:s")


def test_click_runs_on_the_main_thread(center):
    """macOS may report a click on another thread, but opening apps and showing an alert must
    happen on the main one."""
    threads = []
    Notifier(lambda event_id: threads.append(threading.current_thread()))
    called = threading.Event()

    def report():
        click(center)
        called.set()

    reporter = threading.Thread(target=report)
    reporter.start()
    reporter.join(5)
    assert called.is_set() and threads == []
    # What the app's run loop does with the call.
    for _ in range(50):
        Foundation.NSRunLoop.currentRunLoop().runUntilDate_(
            Foundation.NSDate.dateWithTimeIntervalSinceNow_(0.05)
        )
        if threads:
            break
    assert threads == [threading.main_thread()]


def test_failing_click_is_logged(center, monkeypatch):
    monkeypatch.setattr(AppHelper, "callAfter", lambda function, *arguments: function(*arguments))
    Notifier(MagicMock(side_effect=RuntimeError("no alert")))
    done = click(center)
    done.assert_called_once_with()
    assert "no alert" in notifications.error.call_args.args[0]


def test_real_framework_loads():
    """Also registers the block signatures; nothing is asked or sent."""
    framework = notifications.load_framework()
    assert {"UNUserNotificationCenter", "UNMutableNotificationContent", "UNNotificationRequest"} <= (
        set(framework)
    )
