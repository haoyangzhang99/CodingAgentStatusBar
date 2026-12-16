"""What you chose in the Settings window.

Choices are saved, so they survive restarts. Anything you didn't choose follows its default, such
as a Show button, which is there while its app is installed.
"""

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Collection, Mapping, Optional

from .apps import APPS
from .models import HookState, State
from .paths import config_dir

# Files without a version are from when every switch was saved, chosen or not.
VERSION = 2


@dataclass(frozen=True)
class Setting:
    key: str
    default: bool = True
    # With an app's key, it's on by default only while that app is installed.
    app: str = ""

    def default_for(self, installed: Collection[str]) -> bool:
        return self.app in installed if self.app else self.default


SETTINGS: list[Setting] = [
    *(Setting(app.key) for app in APPS),
    *(Setting(f"show_{app.key}", app=app.key) for app in APPS),
    Setting("refresh"),
    Setting("notify_attention", default=False),
    Setting("notify_done", default=False),
]
SETTINGS_BY_KEY: dict[str, Setting] = {setting.key: setting for setting in SETTINGS}


def settings_file() -> Path:
    return config_dir() / "settings.json"


def load_choices() -> dict[str, bool]:
    """Saved choices. Anything missing, unreadable or unknown, such as a setting from an older
    version, is left out."""
    try:
        saved = json.loads(settings_file().read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(saved, dict):
        return {}
    choices = {
        key: saved[key] for key in SETTINGS_BY_KEY if isinstance(saved.get(key), bool)
    }
    if "version" not in saved:
        # On was the default then, and saving one switch saved them all, so only off was chosen.
        choices = {key: on for key, on in choices.items() if not on}
    return choices


def save_choices(choices: Mapping[str, bool]) -> None:
    """Write atomically, readable only by you."""
    path = settings_file()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    # One left by a crash would make opening it for a new file fail.
    temporary.unlink(missing_ok=True)
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as file:
            json.dump({"version": VERSION, **choices}, file, indent=2)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def choose(
    choices: Mapping[str, bool], key: str, enabled: bool, installed: Collection[str]
) -> dict[str, bool]:
    """The choices after a switch is flipped. Off always stays off. Turning something on that is on
    by default goes back to the default."""
    others = {name: on for name, on in choices.items() if name != key}
    if enabled and SETTINGS_BY_KEY[key].default_for(installed):
        return others
    return {**others, key: enabled}


def current_settings(choices: Mapping[str, bool], installed: Collection[str]) -> dict[str, bool]:
    """Every setting: your choice, or its default."""
    return {s.key: choices.get(s.key, s.default_for(installed)) for s in SETTINGS}


def auto_launch_file() -> Path:
    """While it exists, the OpenCode plugin and the hook scripts don't open the app."""
    return config_dir() / "no-autolaunch"


def auto_launches() -> bool:
    return not auto_launch_file().exists()


def set_auto_launch(enabled: bool) -> None:
    path = auto_launch_file()
    if enabled:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.touch(mode=0o600)


def visible_states(
    settings: Mapping[str, bool],
    state: Optional[State],
    codex: Optional[HookState],
    claude: Optional[HookState],
    cursor: Optional[HookState] = None,
    antigravity: Optional[HookState] = None,
) -> tuple[
    Optional[State], Optional[HookState], Optional[HookState], Optional[HookState],
    Optional[HookState],
]:
    """The status without what's turned off in Settings, as if those apps weren't running."""
    return (
        state if settings["opencode"] else None,
        codex if settings["codex"] else None,
        claude if settings["claude"] else None,
        cursor if settings["cursor"] else None,
        antigravity if settings["antigravity"] else None,
    )
