"""Antigravity hooks for Coding Agent Status Bar.

Antigravity (the app, its IDE and its CLI) runs this script on its agent's lifecycle events,
with the event's JSON on stdin:

    python coding-agent-status-bar-antigravity.py <start|turn|ask|answered|stop>

Each Antigravity conversation gets one status file in ~/.config/coding-agent-status-bar/antigravity/
holding only its status, project folder, the Antigravity process's ID and timestamps: never
prompts, messages, tool names, tool arguments or output. Antigravity reads every hook's answer;
this one always exits 0 and prints `{}`, which changes nothing, except that it lets the question
tool run (it needs no approval), so Antigravity behaves as before.

`install` and `uninstall` add or remove one named hook, "coding-agent-status-bar", in
~/.gemini/config/hooks.json, leaving other hooks untouched. Uses the standard library only, so
it can run with `python -I -S`.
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
ANTIGRAVITY_APPS = [
    folder / "Antigravity.app" for folder in (Path("/Applications"), Path.home() / "Applications")
]
CONFIG_DIR = config_home() / "coding-agent-status-bar"
STATUS_DIR = CONFIG_DIR / "antigravity"
GEMINI_DIR = Path.home() / ".gemini"
HOOKS_FILE = GEMINI_DIR / "config" / "hooks.json"
SCRIPT = Path(__file__).resolve()
MARKER = "coding-agent-status-bar-antigravity.py"
# The name of our entry in hooks.json, whose top-level keys name hooks.
HOOK_NAME = "coding-agent-status-bar"
BACKUPS = (".bak-coding-agent-status-bar",)
TIMEOUT = 5
PRUNE_AFTER = 24 * 60 * 60
SHELLS = {"sh", "bash", "zsh", "dash", "fish", "ksh", "tcsh", "csh"}
# The tool the agent uses to ask you a question; it waits for your answer.
QUESTION_TOOL = "ask_question"

# Antigravity event -> argument passed to this script. Antigravity sends no event while it
# waits for an approval, so that can't be shown. It sends no event when a conversation ends
# either; the app hides a finished conversation after a minute.
EVENTS = {
    "SessionStart": "start",
    "PreInvocation": "turn",
    "PreToolUse": "ask",
    "PostToolUse": "answered",
    "Stop": "stop",
}
# Tool events run only for the question tool, so other tool calls aren't slowed down, and this
# script never answers for a tool that may need your approval.
MATCHERS = {"PreToolUse": QUESTION_TOOL, "PostToolUse": QUESTION_TOOL}
# Antigravity requires a PreToolUse answer to name a decision. "allow" only skips an approval
# prompt, which the question tool never has; any other tool gets the empty answer.
EMPTY = "{}"
ALLOW_QUESTION = '{"decision": "allow"}'


# --- Hook events -------------------------------------------------------------------------


def host_pid() -> int:
    """The Antigravity process running this hook, skipping a shell that didn't exec us."""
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


def status_path(conversation_id: object) -> Path | None:
    if not isinstance(conversation_id, str):
        return None
    name = "".join(c for c in conversation_id if c.isalnum() or c in "-_")[:100]
    return STATUS_DIR / f"{name}.json" if name else None


def project_folder(payload: dict) -> str:
    """The conversation's workspace folder, or the agent's working directory without one."""
    paths = payload.get("workspacePaths")
    if isinstance(paths, list) and paths and isinstance(paths[0], str):
        return paths[0]
    cwd = payload.get("cwd")
    return cwd if isinstance(cwd, str) else ""


def read_status(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_status(
    path: Path, payload: dict, pid: int, status: str, question: bool, asked: int | None = None
) -> None:
    """Write atomically, readable only by you. `asked` is when a pending question was asked."""
    now = int(time.time() * 1000)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as file:
            json.dump({
                "version": 1,
                "pid": pid,
                "updated": now,
                "directory": project_folder(payload),
                "status": status,
                "permission": False,
                "question": question,
                **({"asked": now if asked is None else asked} if question else {}),
            }, file)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def prune() -> None:
    """Remove files of conversations untouched for a day; Antigravity never says one ended."""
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
    conversation = payload.get("conversationId")
    # A subagent reports under its own ID; its parent conversation already shows as working.
    root = payload.get("rootConversationId")
    if isinstance(root, str) and root and root != conversation:
        return
    path = status_path(conversation)
    if path is None:
        return
    pid = host_pid()
    if event == "start":
        prune()
        launch_app()
        # Keep a status this process already wrote; replace one left by an earlier process.
        if read_status(path).get("pid") != pid:
            write_status(path, payload, pid, "ready", False)
        return
    tool = payload.get("toolCall")
    asks = isinstance(tool, dict) and tool.get("name") == QUESTION_TOOL
    if event == "turn":
        previous = read_status(path)
        asked = previous.get("asked")
        write_status(path, payload, pid, "busy", previous.get("question") is True,
                     asked if type(asked) is int else None)
    elif event == "ask" and asks:
        write_status(path, payload, pid, "busy", True)
    elif event == "answered" and asks:
        write_status(path, payload, pid, "busy", False)
    elif event == "stop":
        # Background tasks can keep the agent working after its loop ends.
        working = payload.get("fullyIdle") is False
        write_status(path, payload, pid, "busy" if working else "idle", False)


# --- Install and uninstall ---------------------------------------------------------------


def is_ours(handler: object) -> bool:
    return isinstance(handler, dict) and MARKER in str(handler.get("command", ""))


def our_environment() -> str:
    """Sets XDG_CONFIG_HOME for our commands if you use it: desktop apps don't get your shell's
    variables, and every part of the status bar must use the same folder."""
    home = config_home()
    return "" if home == Path.home() / ".config" else f"XDG_CONFIG_HOME={shlex.quote(str(home))} "


def our_command(argument: str) -> str:
    # Antigravity reads a hook's answer from its output. If Python can't even start the script
    # (moved, deleted, or denied by macOS privacy protection), the printf still gives the same
    # answer and exits 0. The "ask" hook runs only for the question tool, as its matcher says.
    script = f"{shlex.quote(sys.executable)} -I -S {shlex.quote(str(SCRIPT))} {argument}"
    answer = ALLOW_QUESTION if argument == "ask" else EMPTY
    return f"{our_environment()}{script} || printf '%s' {shlex.quote(answer)}"


def our_hook() -> dict:
    """Our entry in hooks.json: tool events take matcher groups, the others plain handlers."""
    hook: dict = {}
    for event, argument in EVENTS.items():
        handler = {"type": "command", "command": our_command(argument), "timeout": TIMEOUT}
        if event in MATCHERS:
            hook[event] = [{"matcher": MATCHERS[event], "hooks": [handler]}]
        else:
            hook[event] = [handler]
    return hook


def mentions_us(value: object) -> bool:
    """Whether a hook entry runs this script anywhere inside it."""
    if isinstance(value, dict):
        return is_ours(value) or any(mentions_us(v) for v in value.values())
    if isinstance(value, list):
        return any(mentions_us(v) for v in value)
    return False


def load_hooks() -> dict:
    """Read hooks.json, refusing to rewrite a file with an unexpected shape."""
    config = json.loads(HOOKS_FILE.read_text()) if HOOKS_FILE.exists() else {}
    if not isinstance(config, dict):
        raise ValueError("expected an object of named hooks")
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


def save_hooks(config: dict) -> None:
    backup = HOOKS_FILE.with_name(HOOKS_FILE.name + BACKUPS[0])
    if HOOKS_FILE.exists() and not backup.exists():
        write_private(backup, HOOKS_FILE.read_bytes(), like=HOOKS_FILE)
    HOOKS_FILE.parent.mkdir(parents=True, exist_ok=True)
    # Through a symbolic link, such as to a dotfiles folder, so that the link stays.
    target = Path(os.path.realpath(HOOKS_FILE))
    temporary = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    try:
        write_private(temporary, (json.dumps(config, indent=2) + "\n").encode(), like=target)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def saved(config: dict) -> bool:
    """Save hooks.json, or say why it couldn't be."""
    try:
        save_hooks(config)
    except OSError as exc:
        print(f"Could not write {HOOKS_FILE} ({exc}); left it unchanged.", file=sys.stderr)
        return False
    return True


def install() -> int:
    tighten_backups(HOOKS_FILE)
    if not (GEMINI_DIR / "config").is_dir() and not any(
        app.is_dir() for app in ANTIGRAVITY_APPS
    ):
        print("Antigravity not found (no app or ~/.gemini/config); skipped the Antigravity hooks.")
        return 0
    try:
        config = load_hooks()
    except (ValueError, OSError) as exc:
        print(f"Could not read {HOOKS_FILE} ({exc}); left it unchanged.", file=sys.stderr)
        return 1
    # Our hook from an older location or under another name is replaced, never duplicated.
    others = {
        name: hook for name, hook in config.items()
        if name != HOOK_NAME and not mentions_us(hook)
    }
    updated = {**others, HOOK_NAME: our_hook()}
    if updated == config:
        print(f"The Antigravity hooks in {HOOKS_FILE} are up to date.")
        return 0
    if not saved(updated):
        return 1
    print(f"Added the Antigravity hooks to {HOOKS_FILE}.")
    return 0


def uninstall() -> int:
    tighten_backups(HOOKS_FILE)
    if not HOOKS_FILE.exists():
        return 0
    try:
        config = load_hooks()
    except (ValueError, OSError) as exc:
        print(f"Could not read {HOOKS_FILE} ({exc}); left it unchanged.", file=sys.stderr)
        return 1
    others = {
        name: hook for name, hook in config.items()
        if name != HOOK_NAME and not mentions_us(hook)
    }
    if others != config:
        if not saved(others):
            return 1
        print(f"Removed the Antigravity hooks from {HOOKS_FILE}.")
    return 0


def answer(event: str, payload: object) -> str:
    """The hook's answer: nothing to change, and for the question tool, let it run."""
    tool = payload.get("toolCall") if isinstance(payload, dict) else None
    asks = isinstance(tool, dict) and tool.get("name") == QUESTION_TOOL
    return ALLOW_QUESTION if event == "ask" and asks else EMPTY


def main(argv: list[str]) -> int:
    command = argv[1] if len(argv) > 1 else ""
    if command == "install":
        return install()
    if command == "uninstall":
        return uninstall()
    payload: object = None
    try:
        payload = json.load(sys.stdin)
        if isinstance(payload, dict):
            handle(command, payload)
    except Exception:
        # A status bar must never disrupt Antigravity.
        pass
    print(answer(command, payload))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
