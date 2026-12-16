"""Which parts of the dropdown are shown.

Each part of the dropdown can be turned off in the Settings window. Choices are saved, so they
survive restarts; everything is on until you turn it off.
"""

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .models import HookState, State
from .paths import config_dir


@dataclass(frozen=True)
class Setting:
    key: str
    group: str
    label: str
    help: str


SETTINGS: list[Setting] = [
    Setting("opencode", "Agents", "OpenCode", "OpenCode sessions in the menu bar and dropdown."),
    Setting("codex", "Agents", "Codex", "Codex sessions in the menu bar and dropdown."),
    Setting("claude", "Agents", "Claude Code",
            "Claude Code sessions in the menu bar and dropdown."),
    Setting("cursor", "Agents", "Cursor", "Cursor agent chats in the menu bar and dropdown."),
    Setting("antigravity", "Agents", "Antigravity",
            "Antigravity conversations in the menu bar and dropdown."),
    Setting("show_opencode", "Buttons", "Show OpenCode", "Brings the OpenCode app to the front."),
    Setting("show_codex", "Buttons", "Show Codex", "Brings the Codex app to the front."),
    Setting("show_claude", "Buttons", "Show Claude", "Brings the Claude app to the front."),
    Setting("show_cursor", "Buttons", "Show Cursor", "Brings the Cursor app to the front."),
    Setting("show_antigravity", "Buttons", "Show Antigravity",
            "Brings the Antigravity app to the front."),
    Setting("refresh", "Buttons", "Refresh", "Checks every app again right away."),
]

DEFAULTS: dict[str, bool] = {setting.key: True for setting in SETTINGS}


def settings_file() -> Path:
    return config_dir() / "settings.json"


def load_settings() -> dict[str, bool]:
    """Saved settings, with defaults for anything missing or unreadable. Anything else in the
    file, such as a setting from an older version, is ignored."""
    try:
        saved = json.loads(settings_file().read_text())
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    return {
        key: saved[key] if isinstance(saved.get(key), bool) else default
        for key, default in DEFAULTS.items()
    }


def save_settings(settings: dict[str, bool]) -> None:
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
            json.dump(settings, file, indent=2)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def visible_states(
    settings: dict[str, bool],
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
