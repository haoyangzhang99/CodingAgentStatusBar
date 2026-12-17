"""
Core StatusBarApp class - Main menu bar application.

This module provides the StatusBarApp class which:
- Manages application state and lifecycle
- Polls status snapshots written by the OpenCode desktop bridge plugin, and Codex,
  Claude Code, Cursor and Antigravity hooks
- Combines MenuMixin and HandlersMixin for functionality
"""

import threading
import time
from typing import Optional

import objc
import rumps

from ..core.apps import APPS, installed_apps
from ..core.events import ATTENTION, Event, EventTracker
from ..core.models import Agent, HookState, State, SessionStatus
from ..core.monitor.bridge import read_bridge_state
from ..core.monitor.hooks import (
    read_antigravity_state, read_claude_state, read_codex_state, read_cursor_state,
)
from ..core.settings import current_settings, load_choices, visible_states
from ..ui.menu import MenuBuilder, tint_yellow
from ..ui.notifications import Notifier
from ..utils.logger import info, error, setup_logging

from .handlers import HandlersMixin
from .menu import MenuMixin


def opencode_sessions(state: Optional[State]) -> list[Agent]:
    if state is None or not state.connected:
        return []
    return [agent for inst in state.instances for agent in inst.agents]


def hook_sessions(hooks: Optional[HookState]) -> list[Agent]:
    return hooks.sessions if hooks is not None and hooks.running else []


def status_for(
    state: Optional[State],
    codex: Optional[HookState] = None,
    claude: Optional[HookState] = None,
    cursor: Optional[HookState] = None,
    antigravity: Optional[HookState] = None,
) -> tuple[str, str, bool]:
    """Return (menu bar label, SF Symbol name, needs attention) for all apps together.

    Priority: approvals and questions, then working, done and idle. One app that needs you is
    named, such as "Claude: approval", and so is one working session, such as "Codex working";
    more show how many, such as "2 working".
    """
    if (state is None or not state.connected) and not any(
        hooks is not None and hooks.running for hooks in (codex, claude, cursor, antigravity)
    ):
        return "Agents offline", "terminal", False
    # Short names for the menu bar, such as "Claude working".
    apps = {
        "OpenCode": opencode_sessions(state),
        "Codex": hook_sessions(codex),
        "Claude": hook_sessions(claude),
        "Cursor": hook_sessions(cursor),
        "Antigravity": hook_sessions(antigravity),
    }
    sessions = [s for app_sessions in apps.values() for s in app_sessions]
    waiting = {
        app: [s for s in app_sessions if s.needs_approval or s.has_pending_ask_user]
        for app, app_sessions in apps.items()
    }
    waiting = {app: app_sessions for app, app_sessions in waiting.items() if app_sessions}
    if len(waiting) > 1:
        return "Needs attention", "exclamationmark.circle", True
    for app, app_sessions in waiting.items():
        approval = any(s.needs_approval for s in app_sessions)
        question = any(s.has_pending_ask_user for s in app_sessions)
        if approval and question:
            return f"{app} needs attention", "exclamationmark.circle", True
        if approval:
            return f"{app}: approval", "hand.raised", True
        return f"{app}: answer", "questionmark.circle", True
    busy = [
        (app, s) for app, app_sessions in apps.items()
        for s in app_sessions if s.status == SessionStatus.BUSY
    ]
    if busy:
        # Count sessions, not sub-agents. Codex, Claude Code, Cursor and Antigravity report
        # sub-agents under their session.
        roots = [app for app, s in busy if not s.is_subagent]
        if len(roots) > 1:
            return f"{len(roots)} working", "terminal", False
        # One session, or only an OpenCode session's sub-agents, is working.
        return f"{roots[0] if roots else busy[0][0]} working", "terminal", False
    if sessions:
        return "Done", "checkmark.circle", False
    return "Agents idle", "terminal", False


def hook_fingerprint(hooks: Optional[HookState]) -> tuple:
    """Everything the menu displays about a hook-reported app, for change detection."""
    if hooks is None:
        return ()
    return (hooks.running,) + tuple(
        (
            s.id, s.full_dir, s.status, s.has_pending_ask_user, s.pid, s.host,
            tuple(t.may_need_permission for t in s.tools),
        )
        for s in hooks.sessions
    )


def state_fingerprint(state: Optional[State]) -> tuple:
    """Everything the menu displays, excluding timestamps, for change detection."""
    if state is None:
        return ()
    return (state.connected,) + tuple(
        (
            inst.port,
            inst.host,
            agent.id,
            agent.title,
            agent.full_dir,
            agent.parent_id,
            agent.status,
            agent.has_pending_ask_user,
            tuple((tool.name, tool.may_need_permission) for tool in agent.tools),
        )
        for inst in state.instances
        for agent in inst.agents
    ) + tuple((inst.port, inst.host) for inst in state.instances if not inst.agents)


def status_summary(
    state: Optional[State],
    codex: Optional[HookState] = None,
    claude: Optional[HookState] = None,
    cursor: Optional[HookState] = None,
    antigravity: Optional[HookState] = None,
) -> str:
    """One log line describing the status, without session titles or paths."""
    title = status_for(state, codex, claude, cursor, antigravity)[0]
    opencode, codex_list, claude_list, cursor_list, antigravity_list = (
        opencode_sessions(state), hook_sessions(codex), hook_sessions(claude),
        hook_sessions(cursor), hook_sessions(antigravity),
    )
    sessions = opencode + codex_list + claude_list + cursor_list + antigravity_list
    busy = sum(s.status == SessionStatus.BUSY and not s.is_subagent for s in sessions)
    attention = sum(s.has_pending_ask_user or s.needs_approval for s in sessions)
    return (
        f"{title} (OpenCode sessions: {len(opencode)}, Codex sessions: {len(codex_list)}, "
        f"Claude Code sessions: {len(claude_list)}, Cursor sessions: {len(cursor_list)}, "
        f"Antigravity sessions: {len(antigravity_list)}, working: {busy}, "
        f"needing attention: {attention})"
    )


class StatusBarApp(HandlersMixin, MenuMixin, rumps.App):
    """Main menu bar application.

    Combines:
    - HandlersMixin: Callback handlers (must come first for MRO)
    - MenuMixin: Menu building and preferences
    - rumps.App: macOS menu bar functionality
    """

    POLL_INTERVAL = 2  # seconds
    NOTIFIED_LIMIT = 100

    def __init__(self):
        super().__init__(
            name="Coding Agent Status Bar",
            title="Agents",
            quit_button=None,  # type: ignore[arg-type]  # rumps accepts None to disable quit button
        )

        # State tracking
        self._state: Optional[State] = None
        self._codex: Optional[HookState] = None
        self._claude: Optional[HookState] = None
        self._cursor: Optional[HookState] = None
        self._antigravity: Optional[HookState] = None
        self._state_lock = threading.Lock()
        self._running = True
        self._needs_refresh = True
        self._wake = threading.Event()  # Set to make the monitor loop read again at once
        self._port_names: dict[int, str] = {}
        self._PORT_NAMES_LIMIT = 50
        # Replaced, never changed in place; guarded by _state_lock.
        self._choices: dict[str, bool] = load_choices()
        self._installed: frozenset[str] = installed_apps()
        self._settings: dict[str, bool] = current_settings(self._choices, self._installed)
        self._settings_window = None

        # Notifications
        self._events = EventTracker()
        self._notifier = Notifier(self._on_notification_click)
        # Event ID -> its session, for a notification clicked after the session is gone.
        # Guarded by _state_lock, like _turned_on.
        self._notified: dict[str, Agent] = {}
        # Setting -> when you last turned it on, in milliseconds since 1970.
        self._turned_on: dict[str, float] = {}

        # Menu builder
        self._menu_builder = MenuBuilder(self._port_names, self._PORT_NAMES_LIMIT)

        # Build initial menu
        self._build_static_menu()

        # Start background monitoring
        self._monitor_thread = threading.Thread(
            target=self._run_monitor_loop, daemon=True
        )
        self._monitor_thread.start()

    @rumps.timer(2)
    def _ui_refresh(self, _):
        """Timer callback to refresh UI on main thread."""
        if not getattr(self, "_menu_bar_logged", False) and hasattr(self, "_nsapp"):
            # rumps creates the status item after the app starts.
            item = getattr(self._nsapp, "nsstatusitem", None)
            button = item.button() if item is not None else None
            window = button.window() if button is not None else None
            if item is not None and window is not None:
                info(f"Menu bar ready: visible={item.isVisible()}, frame={window.frame()}")
                self._menu_bar_logged = True
        self._check_installed()
        if self._settings_window is not None and self._settings_window.is_visible():
            self._notifier.check()
            self._update_settings_window()
        if self._needs_refresh:
            # Clear the flag first: a change the monitor finds while the menu is being built
            # sets it again, so the next tick draws it instead of it being lost.
            self._needs_refresh = False
            self._build_menu()
            self._update_title()

    def _check_installed(self):
        """Notice an app that was installed or removed, which changes the Show buttons."""
        installed = installed_apps()
        if installed != self._installed:
            with self._state_lock:
                self._installed = installed
                self._settings = current_settings(self._choices, installed)
            self._needs_refresh = True

    def _sessions_by_app(self) -> dict[str, list[Agent]]:
        with self._state_lock:
            return {
                "claude": hook_sessions(self._claude),
                "codex": hook_sessions(self._codex),
                "antigravity": hook_sessions(self._antigravity),
                "cursor": hook_sessions(self._cursor),
                "opencode": opencode_sessions(self._state),
            }

    def _notify(self):
        """Send the notifications you turned on for what changed since the last reading."""
        by_app = self._sessions_by_app()
        # Follow every session whatever the settings are, so turning a switch on later doesn't
        # report what already happened.
        events = self._events.update((app, s) for app in APPS for s in by_app[app.key])
        for event in events:
            # The main thread changes the settings and reads _notified when you click one.
            with self._state_lock:
                wanted = self._wants(event)
                if wanted:
                    self._notified.pop(event.id, None)
                    self._notified[event.id] = event.agent
                    if len(self._notified) > self.NOTIFIED_LIMIT:
                        del self._notified[next(iter(self._notified))]
            if wanted:
                self._notifier.send(event)

    def _wants(self, event: Event) -> bool:
        """Whether you turned this notification on. Call it with _state_lock held."""
        kind = "notify_attention" if event.kind == ATTENTION else "notify_done"
        return all(
            # It may have happened just before you turned the switch on, since the last reading.
            self._settings[key] and not 0 < event.time < self._turned_on.get(key, 0)
            for key in (event.app.key, kind)
        )

    def _update_title(self):
        """Update the compact status label and native menu bar presentation."""
        with self._state_lock:
            state, codex, claude, cursor, antigravity = visible_states(
                self._settings, self._state, self._codex, self._claude, self._cursor,
                self._antigravity,
            )

        title, symbol, attention = status_for(state, codex, claude, cursor, antigravity)

        # Keep rumps' plain title in sync before styling its native button.
        self.title = title
        nsapp = getattr(self, "_nsapp", None)
        item = getattr(nsapp, "nsstatusitem", None)
        if item is None:
            return
        button = item.button()
        if button is None:
            return

        import AppKit

        # Plain text and a template image let macOS adapt to each Space's menu bar.
        button.setTitle_(title)
        image = AppKit.NSImage.imageWithSystemSymbolName_accessibilityDescription_(
            symbol, title
        )
        if image is not None:
            image = image.copy()
            image.setSize_((16, 16))
            if attention:
                # Color only the icon's pixels; button tint also affects native text.
                image = tint_yellow(image, (16, 16))
            else:
                image.setTemplate_(True)
        button.setImage_(image)
        button.setImagePosition_(AppKit.NSImageLeft)
        button.setContentTintColor_(None)
        button.setAccessibilityLabel_(f"Agents: {title}")
        button.setNeedsDisplay_(True)

    def _redraw_soon(self):
        """Redraw on the main thread without waiting for the next timer tick."""
        from PyObjCTools import AppHelper

        # With a delay, even a tiny one, macOS waits for an open menu to close first.
        AppHelper.callLater(0.01, self._ui_refresh, None)

    def _run_monitor_loop(self):
        """Poll OpenCode, Codex, Claude Code, Cursor and Antigravity status files; log and
        redraw only when something changes."""
        info("Coding Agent Status Bar started")
        last_fingerprint = None
        last_summary = None
        last_error = None

        while self._running:
            start_time = time.monotonic()
            # This thread never ends, so without a pool of its own every object that AppKit
            # autoreleases here, such as in app_running() and host_app(), would stay forever.
            with objc.autorelease_pool():
                # Clear before reading, so a click during the read makes the loop read once more.
                refresh = self._wake.is_set()
                if refresh:
                    self._wake.clear()
                try:
                    new_state = read_bridge_state()
                    new_codex = read_codex_state()
                    new_claude = read_claude_state()
                    new_cursor = read_cursor_state()
                    new_antigravity = read_antigravity_state()
                    with self._state_lock:
                        self._state = new_state
                        self._codex = new_codex
                        self._claude = new_claude
                        self._cursor = new_cursor
                        self._antigravity = new_antigravity
                        settings = self._settings

                    fingerprint = (
                        state_fingerprint(new_state),
                        hook_fingerprint(new_codex),
                        hook_fingerprint(new_claude),
                        hook_fingerprint(new_cursor),
                        hook_fingerprint(new_antigravity),
                    )
                    if fingerprint != last_fingerprint:
                        last_fingerprint = fingerprint
                        self._needs_refresh = True

                    summary = status_summary(
                        *visible_states(
                            settings, new_state, new_codex, new_claude, new_cursor, new_antigravity
                        )
                    )
                    if summary != last_summary:
                        last_summary = summary
                        info(f"Status changed: {summary}")
                    self._notify()
                    last_error = None
                    if refresh:
                        self._needs_refresh = True
                        self._redraw_soon()
                except Exception as e:
                    message = f"Monitor error: {e}"
                    # Repeat failures every 2 seconds would flood the log.
                    if message != last_error:
                        last_error = message
                        error(message)

            elapsed = time.monotonic() - start_time
            self._wake.wait(max(0, self.POLL_INTERVAL - elapsed))

        info("Coding Agent Status Bar stopped")


def main():
    """Main entry point."""
    setup_logging()
    app = StatusBarApp()
    app.run()


if __name__ == "__main__":
    main()
