"""Handlers mixin for StatusBarApp - Contains all callback methods."""

import subprocess
import threading
import time
from typing import Any, Callable, Optional, Union

import rumps

from ..core import login_item
from ..core.apps import APPS_BY_KEY, App, own_app_path
from ..core.models import Agent, Instance
from ..core.processes import host_app
from ..core.settings import (
    auto_launches, choose, current_settings, save_choices, set_auto_launch,
)
from ..ui.notifications import ALLOWED, DENIED, NOT_ASKED, UNAVAILABLE, Notifier
from ..ui.settings import SettingsWindow
from ..utils.logger import info, error

NOTIFICATIONS = ("notify_attention", "notify_done")


class HandlersMixin:
    """Mixin providing callback handlers for StatusBarApp."""

    _wake: threading.Event
    _choices: dict[str, bool]
    _settings: dict[str, bool]
    _installed: frozenset[str]
    _settings_window: Optional[Any]
    _state_lock: threading.Lock
    _notifier: Notifier
    _turned_on: dict[str, float]
    _notified: dict[str, Agent]
    # Provided by MenuMixin and StatusBarApp; stubs here would override them.
    _build_menu: Callable[[], None]
    _update_title: Callable[[], None]
    _sessions_by_app: Callable[[], dict[str, list[Agent]]]

    def _open(self, *arguments: str) -> bool:
        """Bring an app to the front, opening it if needed. Returns whether that worked."""
        try:
            subprocess.run(
                ["/usr/bin/open", *arguments], check=True, capture_output=True, timeout=5,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            error(f"Could not open {arguments[-1]}: {exc}")
            return False
        return True

    def _tell(self, title: str, message: str) -> None:
        """Show an alert, so a click that can't do anything says so."""
        import AppKit

        # A menu bar app isn't active, so its alert would open behind other apps' windows.
        AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        rumps.alert(title, message)

    def _show_app(self, app: App, _=None) -> None:
        """Launch or foreground an app's desktop app."""
        if not self._open("-b", app.bundle_id):
            self._tell(f"Couldn’t open {app.short}", "Check that the app is still installed.")

    def _show_session(self, app: App, session: Union[Agent, Instance, None], _=None) -> None:
        """Bring forward the app a session runs in, such as a terminal, or else the agent's own
        desktop app."""
        # Looked up again, since the process may have ended while the menu was open.
        host = host_app(session.pid, session.updated) if session is not None else None
        if host is None or not self._open(host.path):
            self._show_app(app)

    def _on_notification_click(self, event_id: str) -> None:
        """Do what clicking the session's row does."""
        key, _, session_id = event_id.partition(":")
        app = APPS_BY_KEY.get(key)
        if app is None:
            return
        with self._state_lock:
            gone = self._notified.get(event_id)
        session = next((s for s in self._sessions_by_app()[key] if s.id == session_id), gone)
        self._show_session(app, session)

    def _on_refresh(self, _):
        """Make the monitor loop read every app's status again now, then redraw."""
        info("Manual refresh requested")
        self._wake.set()

    def _open_settings(self, _):
        """Open the Settings window."""
        try:
            if self._settings_window is None:
                self._settings_window = SettingsWindow(self._on_setting_changed)
            self._notifier.check()
            self._update_settings_window()
            self._settings_window.show()
        except Exception as exc:
            error(f"Could not open Settings: {exc}")

    def _update_settings_window(self) -> None:
        """Show every switch as it really is, including those that System Settings or a file you
        made can change."""
        if self._settings_window is None:
            return
        app_path = own_app_path()
        login = login_item.login_state(app_path) if app_path else login_item.OFF
        permission = self._notifier.permission
        self._settings_window.update(
            {
                **self._settings,
                "login_item": login == login_item.ON,
                "auto_launch": auto_launches(),
            },
            installed=self._installed,
            login_available=app_path is not None,
            login_blocked=login == login_item.BLOCKED,
            notifications_available=permission != UNAVAILABLE,
            notifications_denied=permission == DENIED,
            notifications_unanswered=(
                permission == NOT_ASKED and any(self._settings[key] for key in NOTIFICATIONS)
            ),
        )

    def _on_setting_changed(self, key: str, enabled: bool):
        """Apply and save a switch change from the Settings window right away."""
        info(f"Setting changed: {key} {'on' if enabled else 'off'}")
        try:
            if key == "login_item":
                app_path = own_app_path()
                if app_path:
                    login_item.set_login_item(enabled, app_path)
            elif key == "auto_launch":
                set_auto_launch(enabled)
            else:
                with self._state_lock:
                    if enabled:
                        self._turned_on[key] = time.time() * 1000
                    self._choices = choose(self._choices, key, enabled, self._installed)
                    self._settings = current_settings(self._choices, self._installed)
                save_choices(self._choices)
        except (OSError, subprocess.SubprocessError) as exc:
            error(f"Could not save the setting: {exc}")
            self._tell("Couldn’t save this setting", str(exc))
        if key in NOTIFICATIONS and enabled and self._notifier.permission != ALLOWED:
            self._notifier.ask()
        self._update_settings_window()
        self._build_menu()
        self._update_title()
