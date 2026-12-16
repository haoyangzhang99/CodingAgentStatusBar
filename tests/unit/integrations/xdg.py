"""A check shared by the hook script tests."""

import json
import os
import subprocess


def commands(value):
    """Every hook command in a hooks file, whatever its shape."""
    if isinstance(value, dict):
        own = [value["command"]] if isinstance(value.get("command"), str) else []
        return own + [c for v in value.values() for c in commands(v)]
    if isinstance(value, list):
        return [c for v in value for c in commands(v)]
    return []


def check_xdg_config_home(home, run, folder, event, payload, hooks_file):
    """Status files follow XDG_CONFIG_HOME, and the installed hooks remember it, since an app
    started from the Dock doesn't have your shell's variables."""
    xdg = home / "my config"
    (xdg / "coding-agent-status-bar").mkdir(parents=True)
    (xdg / "coding-agent-status-bar/no-autolaunch").touch()
    moved = xdg / "coding-agent-status-bar" / folder
    default = home / ".config/coding-agent-status-bar" / folder

    run(home, event, payload=payload, env={"XDG_CONFIG_HOME": str(xdg)})
    [status] = moved.iterdir()
    assert not default.exists()
    status.unlink()

    # The XDG rules say to ignore a relative path.
    run(home, event, payload=payload, env={"XDG_CONFIG_HOME": "relative"})
    assert len(list(default.iterdir())) == 1

    run(home, "install")
    assert "XDG_CONFIG_HOME" not in hooks_file.read_text()
    run(home, "install", env={"XDG_CONFIG_HOME": str(xdg)})
    installed = commands(json.loads(hooks_file.read_text()))
    assert installed and all(c.startswith("XDG_CONFIG_HOME='") for c in installed)
    command = next(c for c in installed if f" {event} ||" in c)
    environment = {k: v for k, v in os.environ.items() if k != "CURSOR_VERSION"}
    subprocess.run(["/bin/sh", "-c", command], input=json.dumps(payload), text=True, check=True,
                   capture_output=True, env={**environment, "HOME": str(home)}, timeout=30)
    assert len(list(moved.iterdir())) == 1

    run(home, "uninstall")
    assert not commands(json.loads(hooks_file.read_text()))
