"""Tests for Launch at login (core/login_item.py), in a temporary home folder. None of them runs
launchctl, which would change the real login items."""

import plistlib
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from coding_agent_status_bar.core import login_item
from coding_agent_status_bar.core.login_item import BLOCKED, OFF, ON

LABEL = "io.github.haoyangzhang99.CodingAgentStatusBar"


@pytest.fixture
def mac(tmp_path, monkeypatch):
    """The launch agent's path, and what macOS answers about it."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    answers = MagicMock(status=1, disabled="", run=MagicMock())

    def run(command, **kwargs):
        answers.run(command)
        return subprocess.CompletedProcess(command, 0, stdout=answers.disabled)

    monkeypatch.setattr(login_item.subprocess, "run", run)
    monkeypatch.setattr(login_item, "system_status", lambda path: answers.status)
    answers.path = tmp_path / "Library/LaunchAgents" / f"{LABEL}.plist"
    answers.app = str(tmp_path / "Applications/Status Bar.app")
    return answers


def test_turning_it_on_and_off(mac):
    assert login_item.login_state(mac.app) == OFF
    login_item.set_login_item(True, mac.app)
    assert login_item.login_state(mac.app) == ON
    agent = plistlib.loads(mac.path.read_bytes())
    assert agent["Label"] == LABEL and agent["RunAtLoad"] is True
    assert agent["ProgramArguments"] == ["/usr/bin/open", "-g", mac.app]
    # launchd ignores a file that others can change, and needs no other file there.
    assert oct(mac.path.stat().st_mode & 0o777) == "0o644"
    assert list(mac.path.parent.iterdir()) == [mac.path]
    # It's only written, never loaded: that would open the app again now.
    assert all("print-disabled" in c.args[0] for c in mac.run.call_args_list)

    login_item.set_login_item(False, mac.app)
    assert login_item.login_state(mac.app) == OFF and not mac.path.exists()
    login_item.set_login_item(False, mac.app)


@pytest.mark.parametrize("change", [
    {"RunAtLoad": False}, {"Disabled": True},
    {"ProgramArguments": ["/usr/bin/open", "-g", "/elsewhere/Status Bar.app"]},
])
def test_a_file_that_would_not_open_this_app_shows_as_off(mac, change):
    login_item.set_login_item(True, mac.app)
    mac.path.write_bytes(plistlib.dumps({**login_item.contents(mac.app), **change}))
    assert login_item.login_state(mac.app) == OFF


@pytest.mark.parametrize("content", [b"", b"not a plist", plistlib.dumps([])])
def test_a_broken_file_shows_as_off_and_can_be_replaced(mac, content):
    mac.path.parent.mkdir(parents=True)
    mac.path.write_bytes(content)
    assert login_item.login_state(mac.app) == OFF
    login_item.set_login_item(True, mac.app)
    assert login_item.login_state(mac.app) == ON


@pytest.mark.parametrize("status,state", [(0, ON), (1, ON), (2, BLOCKED), (3, ON)])
def test_system_settings_can_turn_it_off(mac, status, state):
    login_item.set_login_item(True, mac.app)
    mac.status = status
    assert login_item.login_state(mac.app) == state


@pytest.mark.parametrize("value,disabled", [
    ("disabled", True), ("enabled", False), ("true", True), ("false", False),
])
def test_launchctl_can_turn_it_off(mac, value, disabled):
    login_item.set_login_item(True, mac.app)
    mac.disabled = f'\tdisabled services = {{\n\t\t"other" => disabled\n\t\t"{LABEL}" => {value}\n\t}}'
    assert login_item.login_state(mac.app) == (BLOCKED if disabled else ON)
    mac.run.reset_mock()
    login_item.set_login_item(True, mac.app)
    enabled = [c.args[0] for c in mac.run.call_args_list if "enable" in c.args[0]]
    assert bool(enabled) is disabled


def test_failing_to_write_leaves_nothing_behind(mac, monkeypatch):
    def fail(*args):
        raise OSError("Disk full")
    monkeypatch.setattr(login_item.os, "replace", fail)
    with pytest.raises(OSError):
        login_item.set_login_item(True, mac.app)
    assert list(mac.path.parent.iterdir()) == []


def test_real_status_of_a_missing_launch_agent(tmp_path):
    """Asks macOS about a file that doesn't exist, which changes nothing."""
    assert login_item.system_status(tmp_path / "none.plist") != login_item.REQUIRES_APPROVAL
