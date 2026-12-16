import json
import os
import subprocess
import sys

import pytest

from coding_agent_status_bar.core import settings
from coding_agent_status_bar.core.models import HookState, Instance, State


@pytest.fixture
def saved(tmp_path, monkeypatch):
    path = tmp_path / "config" / "settings.json"
    monkeypatch.setattr(settings, "settings_file", lambda: path)
    return path


ALL = frozenset({"claude", "codex", "antigravity", "cursor", "opencode"})


def current(installed=ALL):
    return settings.current_settings(settings.load_choices(), installed)


def test_everything_but_notifications_is_on_until_turned_off(saved):
    assert settings.load_choices() == {}
    values = current()
    assert {key for key, on in values.items() if not on} == {"notify_attention", "notify_done"}


def test_show_buttons_follow_what_is_installed(saved):
    values = current({"claude", "codex"})
    assert [key for key in values if key.startswith("show_") and values[key]] == [
        "show_claude", "show_codex",
    ]
    # An agent's sessions show without its desktop app, such as in a terminal.
    assert all(values[key] for key in ALL)


def test_saved_choices_survive_a_restart(saved):
    settings.save_choices({"refresh": False, "show_cursor": True, "show_claude": False})
    assert settings.load_choices() == {"refresh": False, "show_cursor": True, "show_claude": False}
    # They win over what's installed.
    values = current({"claude"})
    assert values["show_cursor"] and not values["show_claude"] and not values["refresh"]
    assert oct(saved.parent.stat().st_mode & 0o777) == "0o700"


@pytest.mark.parametrize("content", [
    "not json",
    "[]",
    json.dumps({"refresh": "no", "codex": 0, "unknown": False}),
    json.dumps({"version": 2, "refresh": "no", "codex": 0, "unknown": False}),
])
def test_unreadable_settings_fall_back_to_defaults(saved, content):
    saved.parent.mkdir(parents=True)
    saved.write_text(content)
    assert settings.load_choices() == {}


def test_files_from_before_choices_were_told_apart_still_load(saved):
    """Saving one switch saved every switch then, so one that's on may never have been chosen: an
    app that isn't installed loses its button. One that's off was turned off, and stays off."""
    old = {key: True for key in (*ALL, *(f"show_{key}" for key in ALL), "refresh")}
    saved.parent.mkdir(parents=True)
    saved.write_text(json.dumps({
        **old, "cursor": False, "show_claude": False, "codex_usage": False, "claude_usage": True,
    }))
    assert settings.load_choices() == {"cursor": False, "show_claude": False}
    values = current({"claude", "codex"})
    assert values["show_codex"] and not values["show_claude"] and not values["show_opencode"]
    # The removed usage settings go away at the next save.
    settings.save_choices(settings.load_choices())
    assert "usage" not in saved.read_text()
    assert current({"claude", "codex"}) == values


def test_an_older_version_can_read_the_file(saved):
    """It treats whatever is missing as on, and ignores what it doesn't know."""
    settings.save_choices({"cursor": False})
    assert json.loads(saved.read_text()) == {"version": 2, "cursor": False}


@pytest.mark.parametrize("before,key,enabled,installed,after", [
    ({}, "refresh", False, ALL, {"refresh": False}),
    ({"refresh": False}, "refresh", True, ALL, {}),
    # Off stays off, whether or not the app is installed now.
    ({}, "show_cursor", False, ALL, {"show_cursor": False}),
    ({"show_cursor": True}, "show_cursor", False, {"claude"}, {"show_cursor": False}),
    # On is a choice only against the default.
    ({"show_cursor": False}, "show_cursor", True, ALL, {}),
    ({"show_cursor": False}, "show_cursor", True, {"claude"}, {"show_cursor": True}),
    ({"cursor": False}, "notify_done", True, ALL, {"cursor": False, "notify_done": True}),
])
def test_flipping_a_switch(before, key, enabled, installed, after):
    assert settings.choose(before, key, enabled, installed) == after
    assert settings.current_settings(after, installed)[key] is enabled


def test_settings_are_readable_only_by_you(saved):
    # The folder may exist already, such as from creating no-autolaunch in it.
    saved.parent.mkdir(parents=True, mode=0o755)
    saved.write_text("{}")
    saved.chmod(0o644)
    settings.save_choices({})
    assert oct(saved.stat().st_mode & 0o777) == "0o600"
    assert oct(saved.parent.stat().st_mode & 0o777) == "0o700"


def test_failed_save_keeps_the_old_file_and_leaves_nothing_behind(saved, monkeypatch):
    settings.save_choices({})
    before = saved.read_bytes()

    def fail(*args):
        raise OSError("Disk full")
    monkeypatch.setattr(settings.os, "replace", fail)
    with pytest.raises(OSError):
        settings.save_choices({"refresh": False})
    assert saved.read_bytes() == before
    assert [path.name for path in saved.parent.iterdir()] == ["settings.json"]


def test_settings_follow_xdg_config_home(tmp_path, monkeypatch):
    monkeypatch.setattr(settings.Path, "home", lambda: tmp_path)
    assert settings.settings_file() == tmp_path / ".config/coding-agent-status-bar/settings.json"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert settings.settings_file() == tmp_path / "xdg/coding-agent-status-bar/settings.json"
    # The XDG rules say to ignore a relative path.
    monkeypatch.setenv("XDG_CONFIG_HOME", "relative")
    assert settings.settings_file() == tmp_path / ".config/coding-agent-status-bar/settings.json"


def test_setting_keys_are_unique():
    keys = [setting.key for setting in settings.SETTINGS]
    assert len(keys) == len(set(keys))


class TestAutoLaunch:
    @pytest.fixture
    def file(self, tmp_path, monkeypatch):
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
        return tmp_path / "coding-agent-status-bar/no-autolaunch"

    def test_on_until_turned_off(self, file):
        assert settings.auto_launches()
        settings.set_auto_launch(False)
        assert file.exists() and not settings.auto_launches()
        settings.set_auto_launch(False)
        settings.set_auto_launch(True)
        assert not file.exists() and settings.auto_launches()
        settings.set_auto_launch(True)

    def test_a_file_you_made_by_hand_shows_as_off(self, file):
        file.parent.mkdir()
        file.touch()
        assert not settings.auto_launches()
        settings.set_auto_launch(True)
        assert not file.exists()


def test_visible_states_leave_out_what_is_turned_off():
    defaults = settings.current_settings({}, ALL)
    state = State(connected=True, instances=[Instance(port=1)])
    apps = [HookState(running=True) for _ in range(4)]
    assert settings.visible_states(defaults, state, *apps) == (state, *apps)
    for index, key in enumerate(("opencode", "codex", "claude", "cursor", "antigravity")):
        visible = settings.visible_states({**defaults, key: False}, state, *apps)
        assert [s is None for s in visible] == [i == index for i in range(5)]


@pytest.mark.skipif(sys.platform != "darwin", reason="AppKit requires macOS")
def test_settings_window_builds_with_appkit():
    """The window builds with real AppKit and a switch click reaches the callback."""
    src = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "src"))
    script = """
import AppKit
from coding_agent_status_bar.core.settings import SETTINGS, current_settings
from coding_agent_status_bar.ui import settings as ui
changes = []
window = ui.SettingsWindow(lambda key, on: changes.append((key, on)))
switches = window._switches
assert set(switches) == {s.key for s in SETTINGS} | {"login_item", "auto_launch"}
for key, switch in switches.items():
    assert switch.accessibilityLabel() and switch.toolTip()
installed = {"claude", "codex"}
values = {**current_settings({"codex": False}, installed), "login_item": False, "auto_launch": True}

def on(key):
    return switches[key].state() == AppKit.NSControlStateValueOn

window.update(values, installed)
assert {key for key in switches if on(key)} == {key for key, value in values.items() if value}
assert all(switch.isEnabled() for switch in switches.values())
missing = [key for key, field in window._not_installed.items() if not field.isHidden()]
assert missing == ["antigravity", "cursor", "opencode"], missing
assert window._note.stringValue() == ui.NOTIFICATION_NOTE

window.update(values, installed, login_blocked=True, notifications_denied=True)
assert window._helps["login_item"].stringValue() == ui.LOGIN_BLOCKED
assert window._note.stringValue() == ui.NOTIFICATIONS_DENIED

window.update(values, installed, notifications_unanswered=True)
assert window._note.stringValue() == ui.NOTIFICATIONS_UNANSWERED

window.update(values, installed, login_available=False, notifications_available=False)
assert {key for key, switch in switches.items() if not switch.isEnabled()} == {
    "login_item", "notify_attention", "notify_done",
}
assert window._helps["login_item"].stringValue() == ui.INSTALLED_APP_ONLY

switch = switches["refresh"]
switch.setState_(AppKit.NSControlStateValueOff)
switch.sendAction_to_(switch.action(), switch.target())
assert changes == [("refresh", False)], changes
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        env={**os.environ, "PYTHONPATH": src},
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
