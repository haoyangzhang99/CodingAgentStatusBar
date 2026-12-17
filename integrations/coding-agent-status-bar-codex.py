"""Codex hooks for Coding Agent Status Bar.

Codex runs this script on its lifecycle events, with the event's JSON on stdin:

    python coding-agent-status-bar-codex.py <start|prompt|tool|permission|stop|end>

Each Codex session gets one status file in ~/.config/coding-agent-status-bar/codex/ holding only
its status, whether a tool is running, project folder, Codex's process ID and a timestamp: never
prompts, messages, tool names, tool arguments or output. Hooks never print or block, so Codex
behaves as before.

`install` and `uninstall` add or remove these hooks in hooks.json in $CODEX_HOME (~/.codex by
default), leaving other hooks untouched. Uses the standard library only, so Codex can run it with
`python -I -S`.
"""

# So uninstall.sh can fall back to the Python that comes with macOS, which is older.
from __future__ import annotations

import json
import os
import shlex
import stat
import subprocess
import sys
import time
from pathlib import Path


def config_home() -> Path:
    """$XDG_CONFIG_HOME, or ~/.config if that's unset or not an absolute path."""
    value = os.environ.get("XDG_CONFIG_HOME", "")
    return Path(value) if os.path.isabs(value) else Path.home() / ".config"


BUNDLE_ID = "io.github.haoyangzhang99.CodingAgentStatusBar"
CONFIG_DIR = config_home() / "coding-agent-status-bar"
STATUS_DIR = CONFIG_DIR / "codex"
DEFAULT_HOOKS_FILE = Path.home() / ".codex" / "hooks.json"
# Codex keeps its files in $CODEX_HOME if you set it.
CODEX_HOME = os.environ.get("CODEX_HOME")
HOOKS_FILE = Path(CODEX_HOME).absolute() / "hooks.json" if CODEX_HOME else DEFAULT_HOOKS_FILE
SCRIPT = Path(__file__).resolve()
# Our hook commands are recognized by this file name, or by its name before the app was
# renamed from OpenCode Status Bar.
MARKERS = ("coding-agent-status-bar-codex.py", "opencode-status-bar-codex.py")
# What our backup's name ends with, now and before the app was renamed.
BACKUPS = (".bak-coding-agent-status-bar", ".bak-opencode-status-bar")
# SessionEnd and Interrupt hooks may not run longer than 3 seconds.
TIMEOUT = 3
PRUNE_AFTER = 24 * 60 * 60
SHELLS = {"sh", "bash", "zsh", "dash", "fish", "ksh", "tcsh", "csh"}

# Codex event -> argument passed to this script. Tool events need a matcher.
EVENTS = {
    "SessionStart": "start",
    "UserPromptSubmit": "prompt",
    "PreToolUse": "tool",
    "PermissionRequest": "permission",
    "PostToolUse": "tool",
    "Stop": "stop",
    "Interrupt": "stop",
    "SessionEnd": "end",
}
MATCHED = {"PreToolUse", "PermissionRequest", "PostToolUse"}

# Argument -> (status, waiting for approval)
STATUS = {
    "prompt": ("busy", False),
    "tool": ("busy", False),
    "permission": ("busy", True),
    "stop": ("idle", False),
}


# --- Hook events -------------------------------------------------------------------------


def host_pid() -> int:
    """The Codex process running this hook, skipping a shell that didn't exec us."""
    pid = os.getppid()
    try:
        result = subprocess.run(
            ["/bin/ps", "-o", "ppid=,comm=", "-p", str(pid)],
            capture_output=True, text=True, timeout=1,
        )
        parent, name = result.stdout.split(None, 1)
        if os.path.basename(name.strip()).lstrip("-") in SHELLS:
            return int(parent)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return pid


def status_path(session_id: object) -> Path | None:
    if not isinstance(session_id, str):
        return None
    name = "".join(c for c in session_id if c.isalnum() or c in "-_")[:100]
    return STATUS_DIR / f"{name}.json" if name else None


def recorded_pid(path: Path) -> object:
    """The Codex process ID in an existing status file, or None."""
    try:
        return json.loads(path.read_text()).get("pid")
    except (OSError, ValueError, AttributeError):
        return None


def write_status(
    path: Path, payload: dict, pid: int, status: str, permission: bool, tool: bool = False
) -> None:
    cwd = payload.get("cwd")
    data = {
        "version": 1,
        "pid": pid,
        "updated": int(time.time() * 1000),
        "directory": cwd if isinstance(cwd, str) else "",
        "status": status,
        "permission": permission,
        "tool": tool,
    }
    STATUS_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(STATUS_DIR, 0o700)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as file:
            json.dump(data, file)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def prune() -> None:
    """Remove files left by sessions that ended without a SessionEnd event."""
    cutoff = time.time() - PRUNE_AFTER
    try:
        for path in STATUS_DIR.iterdir():
            if path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)
    except OSError:
        pass


def launch_app() -> None:
    """Open the menu bar app in the background, without waiting for it."""
    if (CONFIG_DIR / "no-autolaunch").exists():
        return
    app = Path.home() / "Applications" / "Coding Agent Status Bar.app"
    # Fall back to the install path if macOS hasn't indexed the app's ID yet.
    subprocess.Popen(
        [
            "/bin/sh", "-c", '/usr/bin/open -g -b "$1" || /usr/bin/open -g "$2"', "sh",
            BUNDLE_ID, str(app),
        ],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def handle(event: str, payload: dict) -> None:
    path = status_path(payload.get("session_id"))
    if path is None:
        return
    if event == "end":
        path.unlink(missing_ok=True)
    elif event == "start":
        # Compaction restarts a session in the middle of a turn; nothing changes for the user.
        if payload.get("source") == "compact":
            return
        prune()
        launch_app()
        # Keep a status this process already wrote; replace one left by an earlier process,
        # such as a Codex that crashed, whose file the app would otherwise ignore.
        pid = host_pid()
        if recorded_pid(path) != pid:
            write_status(path, payload, pid, "ready", False)
    elif event in STATUS:
        status, permission = STATUS[event]
        # A tool call has started and not finished. Nothing is written while it runs, so this
        # keeps a long one, such as a build, from looking like a turn that ended without an event.
        # PreToolUse and PostToolUse run the same command, so Codex keeps trusting it.
        tool = event == "permission" or (
            event == "tool" and payload.get("hook_event_name") == "PreToolUse"
        )
        write_status(path, payload, host_pid(), status, permission, tool)


# --- Install and uninstall ---------------------------------------------------------------


def is_ours(handler: object) -> bool:
    if not isinstance(handler, dict):
        return False
    command = str(handler.get("command", ""))
    return any(marker in command for marker in MARKERS)


def our_environment() -> str:
    """Sets XDG_CONFIG_HOME for our commands if you use it: desktop apps don't get your shell's
    variables, and every part of the status bar must use the same folder."""
    home = config_home()
    return "" if home == Path.home() / ".config" else f"XDG_CONFIG_HOME={shlex.quote(str(home))} "


def our_command(argument: str) -> str:
    # "|| true" keeps Codex working when Python can't even start the script (moved, deleted, or
    # denied by macOS privacy protection): it exits 2 then, and a UserPromptSubmit or PreToolUse
    # hook that exits 2 blocks your prompt or Codex's tool call.
    script = f"{shlex.quote(sys.executable)} -I -S {shlex.quote(str(SCRIPT))} {argument}"
    return f"{our_environment()}{script} || true"


def our_group(event: str) -> dict:
    command = our_command(EVENTS[event])
    group: dict = {"hooks": [{"type": "command", "command": command, "timeout": TIMEOUT}]}
    if event in MATCHED:
        group = {"matcher": "*", **group}
    return group


def without_ours(groups: list) -> list:
    """The groups without our handlers. A group that had only ours goes; others stay as they are,
    also empty ones."""
    result = []
    for group in groups:
        handlers = [h for h in group.get("hooks", []) if not is_ours(h)]
        if len(handlers) == len(group.get("hooks", [])):
            result.append(group)
        elif handlers:
            result.append({**group, "hooks": handlers})
    return result


def load_hooks(path: Path) -> dict:
    """Read hooks.json, refusing to rewrite a file with an unexpected shape."""
    config = json.loads(path.read_text()) if path.exists() else {}
    if not isinstance(config, dict) or not isinstance(config.setdefault("hooks", {}), dict):
        raise ValueError("expected an object with a \"hooks\" object")
    for event, groups in config["hooks"].items():
        if not isinstance(groups, list) or not all(
            isinstance(g, dict) and isinstance(g.get("hooks", []), list) for g in groups
        ):
            raise ValueError(f"unexpected entries for {event}")
    return config


def write_private(path: Path, content: bytes, like: Path) -> None:
    """Write a new file with the mode of `like`, or readable only by you if that doesn't exist.
    It's private from the start, since these files can hold secrets."""
    path.unlink(missing_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
        file.write(content)
        if like.exists():
            os.fchmod(file.fileno(), stat.S_IMODE(like.stat().st_mode))


def tighten_backups(path: Path) -> None:
    """Earlier versions could leave a backup that more people can read than the file itself."""
    for name in BACKUPS:
        backup = path.with_name(path.name + name)
        try:
            allowed, current = (stat.S_IMODE(p.stat().st_mode) for p in (path, backup))
            if current & ~allowed:
                os.chmod(backup, current & allowed)
        except OSError:
            pass


def save_hooks(path: Path, config: dict) -> None:
    backup = path.with_name(path.name + BACKUPS[0])
    # A backup made under the app's previous name predates all of our hooks, so keep it.
    legacy = path.with_name(path.name + BACKUPS[1])
    if legacy.exists() and not backup.exists():
        legacy.rename(backup)
    if path.exists() and not backup.exists():
        write_private(backup, path.read_bytes(), like=path)
    # Through a symbolic link, such as to a dotfiles folder, so that the link stays.
    target = Path(os.path.realpath(path))
    temporary = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    try:
        write_private(temporary, (json.dumps(config, indent=2) + "\n").encode(), like=target)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def saved(path: Path, config: dict) -> bool:
    """Save hooks.json, or say why it couldn't be."""
    try:
        save_hooks(path, config)
    except OSError as exc:
        print(f"Could not write {path} ({exc}); left it unchanged.", file=sys.stderr)
        return False
    return True


def install() -> int:
    for path in {HOOKS_FILE, DEFAULT_HOOKS_FILE}:
        tighten_backups(path)
    if not HOOKS_FILE.parent.is_dir():
        print(f"Codex not found (no {HOOKS_FILE.parent} folder); skipped the Codex hooks.")
        return 0
    try:
        config = load_hooks(HOOKS_FILE)
    except (ValueError, OSError) as exc:
        print(f"Could not read {HOOKS_FILE} ({exc}); left it unchanged.", file=sys.stderr)
        return 1
    hooks = config["hooks"]
    changed = replaced = False
    for event in EVENTS:
        groups = hooks.get(event, [])
        mine = [g for g in groups if any(is_ours(h) for h in g.get("hooks", []))]
        if mine == [our_group(event)]:
            continue
        # Append, so the positions (and trust) of existing hooks stay the same.
        hooks[event] = without_ours(groups) + [our_group(event)]
        changed = True
        replaced = replaced or bool(mine)
    if changed and not saved(HOOKS_FILE, config):
        return 1
    if changed:
        if replaced:
            print(f"Updated the Codex hooks in {HOOKS_FILE}.")
            print("Their commands changed, so Codex skips them until you trust them again: "
                  "in Codex, run /hooks and trust them.")
        else:
            print(f"Added the Codex hooks to {HOOKS_FILE}.")
            print("Codex skips new hooks until you trust them: in Codex, run /hooks and trust them.")
    else:
        print(f"The Codex hooks in {HOOKS_FILE} are up to date.")
    return 0


def uninstall() -> int:
    """Remove our hooks, also from ~/.codex, where they always went before CODEX_HOME was read."""
    return max(remove_hooks(path) for path in {HOOKS_FILE, DEFAULT_HOOKS_FILE})


def remove_hooks(path: Path) -> int:
    tighten_backups(path)
    if not path.exists():
        return 0
    try:
        config = load_hooks(path)
    except (ValueError, OSError) as exc:
        print(f"Could not read {path} ({exc}); left it unchanged.", file=sys.stderr)
        return 1
    hooks = config["hooks"]
    changed = False
    for event in list(hooks):
        groups = without_ours(hooks[event])
        if groups != hooks[event]:
            changed = True
            if groups:
                hooks[event] = groups
            else:
                del hooks[event]
    if changed and not saved(path, config):
        return 1
    if changed:
        print(f"Removed the Codex hooks from {path}.")
    return 0


def main(argv: list[str]) -> int:
    command = argv[1] if len(argv) > 1 else ""
    if command == "install":
        return install()
    if command == "uninstall":
        return uninstall()
    try:
        payload = json.load(sys.stdin)
        if isinstance(payload, dict):
            handle(command, payload)
    except Exception:
        # A status bar must never disrupt Codex.
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
