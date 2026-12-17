"""Claude Code hooks for Coding Agent Status Bar.

Claude Code runs this script on its lifecycle events, with the event's JSON on stdin:

    python coding-agent-status-bar-claude.py <start|prompt|pre|permission|post|notify|stop|end>

Each Claude Code session gets one status file in ~/.config/coding-agent-status-bar/claude/ holding
only its status, whether a tool or background task is running, project folder, Claude Code's process ID and
timestamps: never prompts, messages, tool names, tool arguments or output. Hooks never print or
block, so Claude Code behaves as before. Cursor runs these hooks for its own chats too; those are ignored here and
reported by the Cursor hooks instead.

`install` and `uninstall` add or remove these hooks in settings.json in $CLAUDE_CONFIG_DIR
(~/.claude by default), leaving other hooks and settings untouched. Both also remove the status
line that earlier versions added there to show subscription usage, and the files it saved; until
then `statusline` does nothing. Uses the standard library only, so it can run with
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
STATUS_DIR = CONFIG_DIR / "claude"
DEFAULT_SETTINGS_FILE = Path.home() / ".claude" / "settings.json"
# Claude Code keeps its settings in $CLAUDE_CONFIG_DIR if you set it.
CLAUDE_DIR = os.environ.get("CLAUDE_CONFIG_DIR")
SETTINGS_FILE = Path(CLAUDE_DIR).absolute() / "settings.json" if CLAUDE_DIR else DEFAULT_SETTINGS_FILE
SCRIPT = Path(__file__).resolve()
# Our hook commands are recognized by this file name, or by its name before the app was
# renamed from OpenCode Status Bar.
MARKERS = ("coding-agent-status-bar-claude.py", "opencode-status-bar-claude.py")
# What our backup's name ends with, now and before the app was renamed.
BACKUPS = (".bak-coding-agent-status-bar", ".bak-opencode-status-bar")
TIMEOUT = 3
PRUNE_AFTER = 24 * 60 * 60
SHELLS = {"sh", "bash", "zsh", "dash", "fish", "ksh", "tcsh", "csh"}
# The tool Claude uses to ask you a question; it waits for an answer, not an approval.
QUESTION_TOOL = "AskUserQuestion"

# Claude Code event -> argument passed to this script.
EVENTS = {
    "SessionStart": "start",
    "UserPromptSubmit": "prompt",
    "PreToolUse": "pre",
    "PermissionRequest": "permission",
    "PostToolUse": "post",
    "PostToolUseFailure": "post",
    "Notification": "notify",
    "Stop": "stop",
    "StopFailure": "stop",
    "SessionEnd": "end",
}
MATCHERS = {
    "PreToolUse": "*",
    "PermissionRequest": "*",
    "PostToolUse": "*",
    "PostToolUseFailure": "*",
    "Notification": "permission_prompt|idle_prompt|elicitation_dialog|elicitation_url_dialog",
}


# --- Hook events -------------------------------------------------------------------------


def host_pid() -> int:
    """The Claude Code process running this hook, skipping a shell that didn't exec us."""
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


def read_status(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def now_ms() -> int:
    return int(time.time() * 1000)


def write_status(
    path: Path, payload: dict, pid: int, status: str, permission: bool, question: bool,
    asked: int | None, tool: bool = False, background: bool = False,
) -> None:
    cwd = payload.get("cwd")
    data = {
        "version": 1,
        "pid": pid,
        "updated": now_ms(),
        "directory": cwd if isinstance(cwd, str) else "",
        "status": status,
        "permission": permission,
        "question": question,
        "tool": tool,
        "background": background,
    }
    if asked is not None:
        data["asked"] = asked
    write_json(path, data)


def write_json(path: Path, data: dict) -> None:
    """Write atomically, readable only by you."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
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


def background_running(payload: dict) -> bool:
    """Whether Stop lists a background task that still runs, such as a command started with
    run_in_background or a background sub-agent. Claude Code wakes Claude when one ends, so
    another turn, and another Stop, follows."""
    tasks = payload.get("background_tasks")
    return isinstance(tasks, list) and any(
        isinstance(task, dict) and task.get("status") == "running" for task in tasks
    )


def run_by_cursor(payload: dict) -> bool:
    """Cursor also runs Claude Code's hooks for its own chats; its hooks report those."""
    return "cursor_version" in payload or bool(os.environ.get("CURSOR_VERSION"))


def handle(event: str, payload: dict) -> None:
    if run_by_cursor(payload):
        return
    path = status_path(payload.get("session_id"))
    if path is None:
        return
    if event == "end":
        path.unlink(missing_ok=True)
        return
    previous = read_status(path)
    pid = host_pid()
    permission = previous.get("permission") is True
    question = previous.get("question") is True
    # A tool call has started and not finished. Nothing is written while it runs, so this keeps a
    # long one, such as a build, from looking like a turn that ended without an event.
    tool = previous.get("tool") is True
    # The last turn ended while background tasks still ran, and no new turn has started. The
    # session keeps working until the turn that Claude Code starts when the last one ends.
    background = previous.get("background") is True
    asks = payload.get("tool_name") == QUESTION_TOOL
    # When Claude last asked you for something in this turn. It stays after you answer, because
    # Claude Code can report the same request again: a question first as a tool and then as a
    # permission request, and an approval once more as a notification a few seconds later. By then
    # a parallel tool may have cleared the flags, so this is what tells it from a new request.
    asked = previous.get("asked")
    if type(asked) is not int:
        asked = None

    def write(
        status: str, permission: bool = False, question: bool = False, asked: int | None = None,
        tool: bool = False, background: bool = background,
    ) -> None:
        if asked is None and (permission or question):
            asked = now_ms()
        write_status(path, payload, pid, status, permission, question, asked, tool, background)

    if event == "start":
        # Compaction restarts a session in the middle of a turn; nothing changes for the user.
        if payload.get("source") == "compact":
            return
        prune()
        launch_app()
        # Keep a status this process already wrote; replace one left by an earlier process.
        if previous.get("pid") != pid:
            write("ready", background=False)
    elif event == "prompt":
        write("busy", background=False)
    elif event == "post":
        write("busy", asked=asked)
    elif event == "pre":
        # Other tools, such as a sub-agent's, may run while a request waits for you.
        write("busy", permission, question or asks, None if asks else asked, tool=True)
    elif event == "permission":
        write("busy", permission or not asks, question or asks, asked if asks else None, True)
    elif event == "notify":
        kind = payload.get("notification_type")
        if kind == "idle_prompt":
            # Pressing Esc ends a turn without an event; this arrives a minute later.
            if previous.get("status") != "idle" and not background:
                write("ready")
        elif kind == "permission_prompt":
            # Sent a few seconds after the request, so it can arrive once the turn is already over.
            if previous.get("status") != "idle" and not background:
                write("busy", True, question, asked, tool)
        elif kind in ("elicitation_dialog", "elicitation_url_dialog"):
            write("busy", permission, True, tool=tool)
    elif event == "stop":
        running = background_running(payload)
        write("busy" if running else "idle", background=running)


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
    # "|| true" keeps Claude Code working when Python can't even start the script (moved, deleted,
    # or denied by macOS privacy protection): it exits 2 then, and a UserPromptSubmit or PreToolUse
    # hook that exits 2 blocks your prompt or Claude's tool call.
    script = f"{shlex.quote(sys.executable)} -I -S {shlex.quote(str(SCRIPT))} {argument}"
    return f"{our_environment()}{script} || true"


def is_our_status_line(line: object) -> bool:
    """Whether this is the status line earlier versions added, to learn Claude's usage. It must
    be that whole command: one of yours may run our script too, and stays."""
    if not isinstance(line, dict):
        return False
    try:
        words = shlex.split(str(line.get("command", "")))
    except ValueError:
        return False
    if words[-2:] == ["||", "true"]:
        words = words[:-2]
    if len(words) < 3:
        return False
    python, *options, script, argument = words
    return (
        os.path.basename(python).startswith("python")
        and options in ([], ["-I", "-S"])
        and os.path.basename(script) in MARKERS
        and argument == "statusline"
    )


def remove_usage_files() -> None:
    """Delete what earlier versions saved to show subscription usage."""
    for folder in {CONFIG_DIR, Path.home() / ".config" / "coding-agent-status-bar"}:
        for name in ("claude-usage.json", "dismissed-reminders.json"):
            try:
                (folder / name).unlink(missing_ok=True)
            except OSError:
                pass


def our_group(event: str) -> dict:
    command = our_command(EVENTS[event])
    group: dict = {"hooks": [{"type": "command", "command": command, "timeout": TIMEOUT}]}
    if event in MATCHERS:
        group = {"matcher": MATCHERS[event], **group}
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


def load_settings(path: Path) -> dict:
    """Read settings.json, refusing to rewrite a file with an unexpected shape."""
    settings = json.loads(path.read_text()) if path.exists() else {}
    if not isinstance(settings, dict) or not isinstance(settings.get("hooks", {}), dict):
        raise ValueError("expected an object whose \"hooks\" is an object")
    for event, groups in settings.get("hooks", {}).items():
        if not isinstance(groups, list) or not all(
            isinstance(g, dict) and isinstance(g.get("hooks", []), list) for g in groups
        ):
            raise ValueError(f"unexpected entries for {event}")
    return settings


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


def save_settings(path: Path, settings: dict) -> None:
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
        write_private(temporary, (json.dumps(settings, indent=2) + "\n").encode(), like=target)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def saved(path: Path, settings: dict) -> bool:
    """Save settings.json, or say why it couldn't be."""
    try:
        save_settings(path, settings)
    except OSError as exc:
        print(f"Could not write {path} ({exc}); left it unchanged.", file=sys.stderr)
        return False
    return True


def install() -> int:
    remove_usage_files()
    tighten_backups(SETTINGS_FILE)
    if SETTINGS_FILE != DEFAULT_SETTINGS_FILE:
        # Earlier versions always used ~/.claude. Hooks there still work for sessions without
        # CLAUDE_CONFIG_DIR, but the status line only hides Claude Code's own footer.
        clean_settings(DEFAULT_SETTINGS_FILE, hooks=False)
    if not SETTINGS_FILE.parent.is_dir():
        print(
            f"Claude Code not found (no {SETTINGS_FILE.parent} folder); "
            "skipped the Claude Code hooks."
        )
        return 0
    try:
        settings = load_settings(SETTINGS_FILE)
    except (ValueError, OSError) as exc:
        print(f"Could not read {SETTINGS_FILE} ({exc}); left it unchanged.", file=sys.stderr)
        return 1
    hooks = settings.setdefault("hooks", {})
    changed = False
    for event in EVENTS:
        groups = hooks.get(event, [])
        mine = [g for g in groups if any(is_ours(h) for h in g.get("hooks", []))]
        if mine == [our_group(event)]:
            continue
        hooks[event] = without_ours(groups) + [our_group(event)]
        changed = True
    old_line = is_our_status_line(settings.get("statusLine"))
    if old_line:
        del settings["statusLine"]
    if (changed or old_line) and not saved(SETTINGS_FILE, settings):
        return 1
    if old_line:
        print(f"Removed the old usage status line from {SETTINGS_FILE}.")
    if changed:
        print(f"Added the Claude Code hooks to {SETTINGS_FILE}.")
    else:
        print(f"The Claude Code hooks in {SETTINGS_FILE} are up to date.")
    return 0


def uninstall() -> int:
    """Remove our hooks and old status line, also from ~/.claude, where they always went before
    CLAUDE_CONFIG_DIR was read."""
    remove_usage_files()
    return max(clean_settings(path) for path in {SETTINGS_FILE, DEFAULT_SETTINGS_FILE})


def clean_settings(path: Path, hooks: bool = True) -> int:
    """Remove the status line earlier versions added to a settings file and, unless told
    otherwise, our hooks."""
    tighten_backups(path)
    if not path.exists():
        return 0
    try:
        settings = load_settings(path)
    except (ValueError, OSError) as exc:
        print(f"Could not read {path} ({exc}); left it unchanged.", file=sys.stderr)
        return 1
    removed = []
    if hooks:
        events = settings.get("hooks", {})
        for event in list(events):
            groups = without_ours(events[event])
            if groups != events[event]:
                removed = ["Claude Code hooks"]
                if groups:
                    events[event] = groups
                else:
                    del events[event]
        if removed and not events:
            del settings["hooks"]
    if is_our_status_line(settings.get("statusLine")):
        del settings["statusLine"]
        removed.append("old usage status line")
    if removed and not saved(path, settings):
        return 1
    if removed:
        for what in removed:
            print(f"Removed the {what} from {path}.")
    return 0


def main(argv: list[str]) -> int:
    command = argv[1] if len(argv) > 1 else ""
    if command == "install":
        return install()
    if command == "uninstall":
        return uninstall()
    try:
        payload = json.load(sys.stdin)
        if isinstance(payload, dict) and command != "statusline":
            handle(command, payload)
    except Exception:
        # A status bar must never disrupt Claude Code.
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
