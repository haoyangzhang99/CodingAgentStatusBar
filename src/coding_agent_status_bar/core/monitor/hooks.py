"""Read the status files written by the Codex, Claude Code, Cursor and Antigravity hooks in
integrations/."""

import json
import math
import os
import time

from ..apps import APPS_BY_KEY, App
from ..models import Agent, HookState, SessionStatus, Tool
from ..paths import config_dir, folder_name
from ..processes import host_app, is_reused

# Finished sessions show as Done for a minute, like OpenCode sessions.
DONE_RETENTION = 60_000
# Some turns end without an event, so a session working this long without one is idle.
STALE_BUSY = 15 * 60_000
# A tool call can run for a long time with no event, such as a long build or render, so a session
# with one in flight keeps working longer. Not forever: a tool you interrupt can end without an
# event, and in a session that stays open nothing else may ever say it stopped. The same holds for
# a Claude Code session whose turn ended while a background task, such as a render, still runs.
STALE_TOOL = 3 * 60 * 60_000


def app_running(bundle_id: str) -> bool:
    """Whether the desktop app with this bundle ID is open."""
    try:
        import AppKit

        return bool(
            AppKit.NSRunningApplication.runningApplicationsWithBundleIdentifier_(bundle_id)
        )
    except Exception:
        return False


def read_codex_state() -> HookState:
    return read_hook_state(APPS_BY_KEY["codex"])


def read_claude_state() -> HookState:
    return read_hook_state(APPS_BY_KEY["claude"])


def read_cursor_state() -> HookState:
    return read_hook_state(APPS_BY_KEY["cursor"])


def read_antigravity_state() -> HookState:
    return read_hook_state(APPS_BY_KEY["antigravity"])


def read_hook_state(app: App) -> HookState:
    """The app runs if its desktop app is open or a session's process is alive."""
    name = app.name
    now = time.time() * 1000
    live = False
    recent: list[tuple[float, Agent]] = []
    for path in (config_dir() / app.key).glob("*.json"):
        try:
            data = json.loads(path.read_text())
            pid, updated, directory = data["pid"], data["updated"], data["directory"]
            status, permission = data["status"], data["permission"]
            # Codex and Cursor can't report questions, so their files have no "question".
            question = data.get("question", False)
            # Whether a tool call has started and not finished; older files don't say.
            tool = data.get("tool", False)
            # Whether Claude Code's turn ended while a background task still runs.
            background = data.get("background", False)
            # Without it, as for Codex, the request itself was the last thing written.
            asked = data.get("asked", updated)
            if (
                data["version"] != 1
                or type(pid) is not int
                or pid <= 0
                or type(updated) not in (int, float)
                or not math.isfinite(updated)
                or type(asked) not in (int, float)
                or not math.isfinite(asked)
                or not isinstance(directory, str)
                or status not in ("ready", "busy", "idle")
                or type(permission) is not bool
                or type(question) is not bool
                or type(tool) is not bool
                or type(background) is not bool
            ):
                continue
            # Sessions of a process that has exited are over.
            os.kill(pid, 0)
            if is_reused(pid, updated):
                continue
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        live = True
        age = max(0, now - updated)
        # Waiting for you can take as long as you're away; working can't.
        if status == "busy" and not (permission or question) and age > (
            STALE_TOOL if tool or background else STALE_BUSY
        ):
            status = "idle"
        if status == "ready" or (status == "idle" and age > DONE_RETENTION):
            continue
        host = host_app(pid, updated)
        recent.append((updated, Agent(
            id=path.stem,
            title=folder_name(directory) or name,
            dir=folder_name(directory),
            full_dir=directory,
            status=SessionStatus.BUSY if status == "busy" else SessionStatus.IDLE,
            tools=[Tool(name="Approval required", permission_pending=True)] if permission else [],
            has_pending_ask_user=question,
            ask_user_title=f"{name} needs your answer" if question else "",
            pid=pid,
            updated=updated,
            asked=asked if permission or question else 0,
            # Nothing rewrites the file after a turn ends, until the next one starts.
            finished=updated if status == "idle" else 0,
            host=host.name if host else "",
        )))
    recent.sort(key=lambda item: item[0], reverse=True)
    return HookState(
        running=live or app_running(app.bundle_id),
        sessions=[agent for _, agent in recent],
    )
