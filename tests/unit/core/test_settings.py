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


def test_everything_is_on_until_turned_off(saved):
    assert settings.load_settings() == settings.DEFAULTS
    assert all(settings.DEFAULTS.values())


def test_saved_settings_survive_a_restart(saved):
    settings.save_settings({**settings.DEFAULTS, "refresh": False})
    assert settings.load_settings() == {**settings.DEFAULTS, "refresh": False}
    assert oct(saved.parent.stat().st_mode & 0o777) == "0o700"


@pytest.mark.parametrize("content", [
    "not json",
    "[]",
    json.dumps({"refresh": "no", "codex": 0, "unknown": False}),
])
def test_unreadable_settings_fall_back_to_defaults(saved, content):
    saved.parent.mkdir(parents=True)
    saved.write_text(content)
    assert settings.load_settings() == settings.DEFAULTS


def test_settings_from_before_usage_was_removed_still_load(saved):
    saved.parent.mkdir(parents=True)
    saved.write_text(json.dumps({"codex_usage": False, "claude_usage": True, "cursor": False}))
    loaded = settings.load_settings()
    assert loaded == {**settings.DEFAULTS, "cursor": False}
    assert not any("usage" in key for key in loaded)
    # The removed keys go away at the next save.
    settings.save_settings(loaded)
    assert "usage" not in saved.read_text()


def test_settings_are_readable_only_by_you(saved):
    # The folder may exist already, such as from creating no-autolaunch in it.
    saved.parent.mkdir(parents=True, mode=0o755)
    saved.write_text("{}")
    saved.chmod(0o644)
    settings.save_settings(settings.DEFAULTS)
    assert oct(saved.stat().st_mode & 0o777) == "0o600"
    assert oct(saved.parent.stat().st_mode & 0o777) == "0o700"


def test_failed_save_keeps_the_old_file_and_leaves_nothing_behind(saved, monkeypatch):
    settings.save_settings(settings.DEFAULTS)
    before = saved.read_bytes()

    def fail(*args):
        raise OSError("Disk full")
    monkeypatch.setattr(settings.os, "replace", fail)
    with pytest.raises(OSError):
        settings.save_settings({**settings.DEFAULTS, "refresh": False})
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


def test_visible_states_leave_out_what_is_turned_off():
    state = State(connected=True, instances=[Instance(port=1)])
    apps = [HookState(running=True) for _ in range(4)]
    assert settings.visible_states(settings.DEFAULTS, state, *apps) == (state, *apps)
    for index, key in enumerate(("opencode", "codex", "claude", "cursor", "antigravity")):
        visible = settings.visible_states({**settings.DEFAULTS, key: False}, state, *apps)
        assert [s is None for s in visible] == [i == index for i in range(5)]


@pytest.mark.skipif(sys.platform != "darwin", reason="AppKit requires macOS")
def test_settings_window_builds_with_appkit():
    """The window builds with real AppKit and a switch click reaches the callback."""
    src = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "src"))
    script = (
        "import AppKit\n"
        "from coding_agent_status_bar.core.settings import DEFAULTS, SETTINGS\n"
        "from coding_agent_status_bar.ui.settings import SettingsWindow\n"
        "changes = []\n"
        "window = SettingsWindow(lambda key, on: changes.append((key, on)))\n"
        "assert set(window._switches) == {s.key for s in SETTINGS}\n"
        "window.update({**DEFAULTS, 'codex': False})\n"
        "assert window._switches['codex'].state() == AppKit.NSControlStateValueOff\n"
        "assert window._switches['claude'].state() == AppKit.NSControlStateValueOn\n"
        "switch = window._switches['refresh']\n"
        "switch.setState_(AppKit.NSControlStateValueOff)\n"
        "switch.sendAction_to_(switch.action(), switch.target())\n"
        "assert changes == [('refresh', False)], changes\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        env={**os.environ, "PYTHONPATH": src},
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
