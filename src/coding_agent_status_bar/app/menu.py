"""
Menu mixin for StatusBarApp - Contains menu building methods.

This module provides the MenuMixin class with:
- Static menu building (_build_static_menu)
- Dynamic menu building (_build_menu)
"""

import threading
from functools import partial
from typing import Any, Callable, Optional, Union

import rumps

from ..core.apps import APPS, App
from ..core.models import Agent, HookState, Instance, State
from ..core.settings import visible_states
from ..ui.menu import MenuBuilder, OnSelect, forget, set_menu_symbol


class MenuMixin:
    """Mixin providing menu building methods for StatusBarApp."""

    # Type hints for attributes from StatusBarApp
    _state: Optional[State]
    _codex: Optional[HookState]
    _claude: Optional[HookState]
    _cursor: Optional[HookState]
    _antigravity: Optional[HookState]
    _settings: dict[str, bool]
    _installed: frozenset[str]
    _state_lock: threading.Lock
    _menu_builder: MenuBuilder

    # Menu items (will be set by _build_static_menu)
    _show_items: dict[str, rumps.MenuItem]
    _refresh_item: rumps.MenuItem
    _settings_item: rumps.MenuItem
    _quit_item: rumps.MenuItem
    _session_items: list

    # Handlers (provided by HandlersMixin; stubs here would override them)
    _on_refresh: Callable[[Any], None]
    _show_app: Callable[..., None]
    _show_session: Callable[..., None]
    _open_settings: Callable[[Any], None]

    def _build_static_menu(self):
        """Build the static menu items."""
        self._show_items = {}
        for app in APPS:
            item = rumps.MenuItem(f"Show {app.short}", callback=partial(self._show_app, app))
            set_menu_symbol(item, "macwindow")
            self._show_items[app.key] = item
        self._refresh_item = rumps.MenuItem("Refresh", callback=self._on_refresh)
        set_menu_symbol(self._refresh_item, "arrow.clockwise")
        self._settings_item = rumps.MenuItem("Settings…", callback=self._open_settings, key=",")
        set_menu_symbol(self._settings_item, "gearshape")
        self._quit_item = rumps.MenuItem("Quit", callback=rumps.quit_application, key="q")
        set_menu_symbol(self._quit_item, "power")

        # Rows made by the last build, which the next one replaces.
        self._session_items: list = [rumps.MenuItem("Loading…", callback=None)]
        # Initial menu
        self.menu = [
            *self._buttons(self._settings),
            None,
            *self._session_items,
            None,
            *self._footer(self._settings),
        ]

    def _buttons(self, settings: dict[str, bool]) -> list:
        """The Show buttons that are turned on in Settings."""
        return [self._show_items[app.key] for app in APPS if settings[f"show_{app.key}"]]

    def _footer(self, settings: dict[str, bool]) -> list:
        """Refresh if it's turned on, then Settings and Quit, which always show."""
        refresh = [self._refresh_item] if settings["refresh"] else []
        return [*refresh, self._settings_item, None, self._quit_item]

    def _on_select(self, app: App) -> OnSelect:
        """What clicking one of an app's rows does. A row with nothing to bring forward can't be
        clicked."""
        def callback_for(session: Union[Agent, Instance, None]) -> Optional[Callable]:
            if app.key in self._installed or (session is not None and session.host):
                return partial(self._show_session, app, session)
            return None

        return callback_for

    def _section(self, app: App, state: Any, settings: dict[str, bool]) -> list:
        """An app's rows, or nothing if it's turned off in Settings or there's nothing to show."""
        on_select = self._on_select(app)
        if app.key != "opencode":
            return self._menu_builder.build_hook_items(state, app.name, on_select=on_select)
        running = state is not None and state.connected
        if not settings["opencode"] or not (running or "opencode" in self._installed):
            return []
        return self._menu_builder.build_dynamic_items(state, on_select=on_select)

    def _build_menu(self):
        """Build the menu from current state."""
        with self._state_lock:
            state = self._state
            codex = self._codex
            claude = self._claude
            cursor = self._cursor
            antigravity = self._antigravity
            settings = self._settings

        states = dict(zip(
            ("opencode", "codex", "claude", "cursor", "antigravity"),
            visible_states(settings, state, codex, claude, cursor, antigravity),
        ))
        sections = [self._section(app, states[app.key], settings) for app in APPS]

        # Rebuild complete menu (rumps.App.menu has .add()/.clear() but no type stubs)
        self.menu.clear()  # type: ignore[attr-defined]
        buttons = self._buttons(settings)
        for item in buttons:
            self.menu.add(item)  # type: ignore[attr-defined]
        for items in (section for section in sections if section):
            if len(self.menu):  # type: ignore[arg-type]
                self.menu.add(None)  # type: ignore[attr-defined]
            for item in items:
                self.menu.add(item)  # type: ignore[attr-defined]

        if len(self.menu):  # type: ignore[arg-type]
            self.menu.add(None)  # type: ignore[attr-defined]
        for item in self._footer(settings):
            self.menu.add(item)  # type: ignore[attr-defined]

        # The rows are made again each time; without this, every rebuild would keep the old ones.
        forget(self._session_items)
        self._session_items = [item for items in sections for item in items]
