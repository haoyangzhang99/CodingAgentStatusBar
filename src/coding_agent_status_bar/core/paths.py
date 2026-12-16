"""Folders shared with the OpenCode plugin and the hook scripts in integrations/."""

import os
from pathlib import Path


def config_dir() -> Path:
    """The app's folder in $XDG_CONFIG_HOME, or in ~/.config if that's unset or not an absolute
    path. The plugin, the hook scripts and the install scripts follow the same rule."""
    value = os.environ.get("XDG_CONFIG_HOME", "")
    home = Path(value) if os.path.isabs(value) else Path.home() / ".config"
    return home / "coding-agent-status-bar"


def folder_name(directory: str) -> str:
    """The last part of a path, or "" for "/" and an empty path."""
    return os.path.basename(directory.rstrip("/"))
