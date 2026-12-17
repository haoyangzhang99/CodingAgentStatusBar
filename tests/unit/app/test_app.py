"""
Tests for StatusBarApp (rumps menu bar application).

Tests the application logic, callbacks, and state management.
Mocks rumps and external dependencies to test behavior without UI.

Consolidated tests: Each test validates multiple related assertions for better coverage.
"""

import json
import sys
import os
import subprocess
import threading
import time
import pytest
from typing import cast
from unittest.mock import MagicMock, patch

pytestmark = pytest.mark.xdist_group(name="app_tests_sequential")


# Create comprehensive rumps mock BEFORE importing app
class MockMenuItem:
    """Mock rumps.MenuItem with proper menu behavior."""

    def __init__(self, title="", callback=None, **kwargs):
        self.title = title
        self.callback = callback
        self._items = {}
        self.state = 0
        self._menuitem = MagicMock()
        self.parent = None

    def add(self, item):
        if isinstance(item, MockMenuItem):
            self._items[item.title] = item
            item.parent = self
        elif item is None:
            # Separator
            pass

    def clear(self):
        self._items = {}

    def values(self):
        return list(self._items.values())

    def __iter__(self):
        return iter(self._items.values())


class MockMenu:
    """Mock rumps menu with proper list-like and method behavior."""

    def __init__(self):
        self._items = []
        self._clear_called = False
        self._add_calls = []

    def clear(self):
        self._items = []
        self._clear_called = True

    def add(self, item):
        self._items.append(item)
        self._add_calls.append(item)

    def __setitem__(self, key, value):
        pass

    def __getitem__(self, key):
        return self._items[key] if isinstance(key, int) else None

    def __iter__(self):
        return iter(self._items)

    def __len__(self):
        return len(self._items)


class MockApp:
    """Mock rumps.App base class."""

    def __init__(self, name="", title="", quit_button=None, **kwargs):
        self.name = name
        self.title = title
        self._menu = MockMenu()

    @property
    def menu(self):
        return self._menu

    @menu.setter
    def menu(self, value):
        # When assigning a list, convert to MockMenu items
        if isinstance(value, list):
            self._menu = MockMenu()
            for item in value:
                self._menu.add(item)
        else:
            self._menu = value

    def run(self):
        pass


@pytest.fixture(scope="function", autouse=True)
def setup_rumps_mock():
    """Setup rumps mock for each test function.

    Function-scoped to prevent test pollution in parallel execution.
    Each test gets fresh mocks instead of sharing module-level state.
    """
    original_rumps = sys.modules.get("rumps", None)

    rumps_mock = MagicMock()
    rumps_mock.App = MockApp
    rumps_mock.MenuItem = MockMenuItem
    rumps_mock.timer = lambda interval: lambda f: f
    rumps_mock.quit_application = MagicMock()

    sys.modules["rumps"] = rumps_mock

    yield rumps_mock

    if original_rumps is not None:
        sys.modules["rumps"] = original_rumps
        if "coding_agent_status_bar.app" in sys.modules:
            del sys.modules["coding_agent_status_bar.app"]


@pytest.fixture
def mock_dependencies():
    """Mock all external dependencies for StatusBarApp.

    Strategy: Patch at SOURCE level BEFORE reloading the app module.
    This ensures that when the module is reloaded, all imports resolve
    to our mocks rather than the real functions.
    """
    # Create mock objects
    mock_menu_builder = MagicMock()
    mock_read_state = MagicMock()
    mock_info = MagicMock()
    mock_error = MagicMock()
    mock_debug = MagicMock()

    # Configure mocks

    mock_builder_instance = MagicMock()
    mock_builder_instance.build_dynamic_items.return_value = []
    mock_builder_instance.build_hook_items.return_value = []
    mock_menu_builder.return_value = mock_builder_instance

    from coding_agent_status_bar.core.models import HookState

    # Tests must never see the real Codex, Claude or Cursor apps or status files.
    mock_read_codex = MagicMock(return_value=HookState())
    mock_read_claude = MagicMock(return_value=HookState())
    mock_read_cursor = MagicMock(return_value=HookState())
    mock_read_antigravity = MagicMock(return_value=HookState())

    # Patch at SOURCE level (where functions are defined)
    # Then reload the app module so imports resolve to mocks
    with (
        patch("coding_agent_status_bar.ui.menu.MenuBuilder", mock_menu_builder),
        patch("coding_agent_status_bar.core.monitor.bridge.read_bridge_state", mock_read_state),
        patch("coding_agent_status_bar.core.monitor.hooks.read_codex_state", mock_read_codex),
        patch("coding_agent_status_bar.core.monitor.hooks.read_claude_state", mock_read_claude),
        patch("coding_agent_status_bar.core.monitor.hooks.read_cursor_state", mock_read_cursor),
        patch(
            "coding_agent_status_bar.core.monitor.hooks.read_antigravity_state",
            mock_read_antigravity,
        ),
        # Every app is installed, whatever this Mac has.
        patch("coding_agent_status_bar.core.apps.is_installed", return_value=True),
        patch("coding_agent_status_bar.utils.logger.info", mock_info),
        patch("coding_agent_status_bar.utils.logger.error", mock_error),
        patch("coding_agent_status_bar.utils.logger.debug", mock_debug),
    ):
        # Remove ALL cached app modules so they get re-imported with mocks
        # The app package has: __init__, core, menu, handlers
        modules_to_remove = [
            "coding_agent_status_bar.app",
            "coding_agent_status_bar.app.core",
            "coding_agent_status_bar.app.menu",
            "coding_agent_status_bar.app.handlers",
        ]
        for mod_name in modules_to_remove:
            if mod_name in sys.modules:
                del sys.modules[mod_name]

        # Now import the app module - imports will resolve to mocks
        import coding_agent_status_bar.app  # noqa: F401

        yield {
            "menu_builder": mock_menu_builder,
            "builder_instance": mock_builder_instance,
            "read_state": mock_read_state,
            "read_codex": mock_read_codex,
            "read_claude": mock_read_claude,
            "read_cursor": mock_read_cursor,
            "read_antigravity": mock_read_antigravity,
            "info": mock_info,
            "error": mock_error,
            "debug": mock_debug,
        }

        # Clean up - remove all app modules so next test gets fresh ones
        for mod_name in modules_to_remove:
            if mod_name in sys.modules:
                del sys.modules[mod_name]


def create_app_with_mocks(mock_dependencies, skip_monitor=True):
    """Helper to create StatusBarApp with proper mocking."""
    from coding_agent_status_bar.app import StatusBarApp

    if skip_monitor:
        with patch.object(StatusBarApp, "_run_monitor_loop"):
            app = StatusBarApp()
    else:
        app = StatusBarApp()

    return app


class Guarded(dict):
    """A dict that notes each use without the lock that guards it."""

    def __init__(self, lock, unlocked, *args):
        super().__init__(*args)
        self._lock, self._unlocked = lock, unlocked

    def _check(self, name):
        # An assertion here would be caught by the monitor loop, so it's noted instead.
        if not self._lock.locked():
            self._unlocked.append(name)

    def __getitem__(self, key):
        self._check("get")
        return super().__getitem__(key)

    def get(self, *args):
        self._check("get")
        return super().get(*args)

    def __setitem__(self, key, value):
        self._check("set")
        super().__setitem__(key, value)

    def pop(self, *args):
        self._check("pop")
        return super().pop(*args)

    def __delitem__(self, key):
        self._check("del")
        super().__delitem__(key)


def get_title(app) -> str:
    """Get app title as string (handles None case for type checker)."""
    return str(app.title) if app.title else ""


# =============================================================================
# Group 1: Init (2 → 1 test)
# =============================================================================


class TestStatusBarAppInit:
    """Tests for StatusBarApp.__init__"""

    def test_init_full(self, mock_dependencies):
        """App should initialize state and the monitor thread, and nothing else."""
        from coding_agent_status_bar.app import StatusBarApp

        app = create_app_with_mocks(mock_dependencies)

        # State initialization
        assert app._state is None
        assert app._codex is None
        assert app._claude is None
        assert app.title == "Agents"
        assert app._running  # Direct boolean assertion
        assert app._needs_refresh  # Direct boolean assertion

        # Class constants
        assert StatusBarApp.POLL_INTERVAL == 2
        assert app._PORT_NAMES_LIMIT == 50

        mock_dependencies["menu_builder"].assert_called_once()
        # Status is only read by the background loop, never during startup.
        mock_dependencies["read_state"].assert_not_called()
        mock_dependencies["read_codex"].assert_not_called()
        mock_dependencies["read_claude"].assert_not_called()
        # Verify thread exists and is configured correctly
        assert hasattr(app, "_monitor_thread")
        assert app._monitor_thread.daemon  # Direct boolean assertion


@pytest.mark.skipif(sys.platform != "darwin", reason="rumps requires macOS")
def test_app_imports_in_a_fresh_process():
    """The real app package imports cleanly, catching references to removed code."""
    src = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "src"))
    script = (
        "import coding_agent_status_bar.app as app\n"
        "assert callable(app.main)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        env={**os.environ, "PYTHONPATH": src},
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr


# =============================================================================
# Group 2: Static Menu (1 test - unchanged)
# =============================================================================


class TestBuildStaticMenu:
    """Tests for StatusBarApp._build_static_menu"""

    def test_build_static_menu_creates_all_items(self, mock_dependencies):
        """Should create Show OpenCode, refresh and quit, without removed features."""
        app = create_app_with_mocks(mock_dependencies)

        # All menu items exist
        assert list(app._show_items) == ["claude", "codex", "antigravity", "cursor", "opencode"]
        for item in app._show_items.values():
            assert item._menuitem.setImage_.call_args.args[0].isTemplate()
        assert hasattr(app, "_refresh_item")
        assert app._refresh_item.title == "Refresh"
        refresh_image = app._refresh_item._menuitem.setImage_.call_args.args[0]
        assert refresh_image.isTemplate()
        assert hasattr(app, "_quit_item")
        assert hasattr(app, "menu")
        titles = [getattr(item, "title", None) for item in app.menu]
        assert not any("Dashboard" in str(t) or "Preferences" in str(t) for t in titles)
        assert not hasattr(app, "_make_interval_callback")
        assert not hasattr(app, "_make_ask_timeout_callback")
        assert not hasattr(app, "_show_dashboard")


# =============================================================================
# Group 5: UI Refresh (1 test - unchanged)
# =============================================================================


class TestUIRefresh:
    """Tests for StatusBarApp._ui_refresh"""

    @pytest.mark.parametrize(
        "needs_refresh,should_rebuild",
        [
            (True, True),
            (False, False),
        ],
    )
    def test_ui_refresh_behavior(
        self, mock_dependencies, needs_refresh, should_rebuild
    ):
        """Should rebuild menu only when _needs_refresh is True."""
        app = create_app_with_mocks(mock_dependencies)
        app._needs_refresh = needs_refresh

        app._build_menu = MagicMock()
        app._update_title = MagicMock()

        app._ui_refresh(None)

        if should_rebuild:
            app._build_menu.assert_called_once()
            app._update_title.assert_called_once()
            assert not app._needs_refresh  # Direct boolean assertion
        else:
            app._build_menu.assert_not_called()
            app._update_title.assert_not_called()

    @pytest.mark.parametrize("missing", ["item", "button", "window"])
    def test_status_item_that_is_not_ready_does_not_stop_the_redraw(self, mock_dependencies, missing):
        app = create_app_with_mocks(mock_dependencies)
        app._build_menu = MagicMock()
        app._update_title = MagicMock()
        item = MagicMock()
        app._nsapp = MagicMock(nsstatusitem=item)
        if missing == "item":
            app._nsapp.nsstatusitem = None
        elif missing == "button":
            item.button.return_value = None
        else:
            item.button.return_value.window.return_value = None
        app._ui_refresh(None)
        app._build_menu.assert_called_once_with()
        assert not getattr(app, "_menu_bar_logged", False)

        # It's logged once the item is in the menu bar.
        app._nsapp = MagicMock()
        app._ui_refresh(None)
        assert app._menu_bar_logged

    def test_change_found_while_drawing_is_drawn_next_tick(self, mock_dependencies):
        """A change the monitor thread finds during a redraw must not be lost."""
        app = create_app_with_mocks(mock_dependencies)
        app._needs_refresh = True

        def monitor_finds_a_change():
            app._needs_refresh = True

        app._build_menu = MagicMock(side_effect=monitor_finds_a_change)
        app._update_title = MagicMock()

        app._ui_refresh(None)
        assert app._needs_refresh
        app._ui_refresh(None)
        assert app._build_menu.call_count == 2


# =============================================================================
# Group 6: Build Menu (2 → 1 test)
# =============================================================================


class TestBuildMenu:
    """Tests for StatusBarApp._build_menu"""

    ORDER = ["claude", "codex", "antigravity", "cursor", "opencode"]
    SHOW = {
        "claude": ("Show Claude", "com.anthropic.claudefordesktop"),
        "codex": ("Show Codex", "com.openai.codex"),
        "antigravity": ("Show Antigravity", "com.google.antigravity"),
        "cursor": ("Show Cursor", "com.todesktop.230313mzl4w4u92"),
        "opencode": ("Show OpenCode", "ai.opencode.desktop"),
    }

    @staticmethod
    def _rows(mock_dependencies):
        """One row per app, whatever its state."""
        rows = {name: MockMenuItem(name) for name in
                ("Claude Code", "Codex", "Antigravity", "Cursor", "OpenCode")}
        builder = mock_dependencies["builder_instance"]
        builder.build_dynamic_items.return_value = [rows["OpenCode"]]
        builder.build_hook_items.side_effect = lambda state, name, on_select: [rows[name]]
        return rows

    @pytest.mark.parametrize("position", range(5))
    def test_show_buttons_come_first_in_order_and_launch_desktop(self, mock_dependencies, position):
        title, bundle_id = self.SHOW[self.ORDER[position]]
        app = create_app_with_mocks(mock_dependencies)
        assert app.menu[position].title == title
        app._build_menu()
        assert app.menu[position] is app._show_items[self.ORDER[position]]
        with patch("coding_agent_status_bar.app.handlers.subprocess.run") as run:
            app.menu[position].callback(None)
        run.assert_called_once_with(
            ["/usr/bin/open", "-b", bundle_id], check=True, capture_output=True, timeout=5,
        )

    @pytest.mark.parametrize("failure", [
        OSError("Unavailable"), subprocess.TimeoutExpired("open", 5),
        subprocess.CalledProcessError(1, "open"),
    ])
    def test_a_button_that_cannot_open_its_app_says_so(self, mock_dependencies, failure):
        app = create_app_with_mocks(mock_dependencies)
        app._tell = MagicMock()
        with patch("coding_agent_status_bar.app.handlers.subprocess.run", side_effect=failure), \
             patch("coding_agent_status_bar.app.handlers.error") as log_error:
            app.menu[0].callback(None)
        log_error.assert_called_once()
        app._tell.assert_called_once()
        assert "Claude" in app._tell.call_args.args[0]

    def test_sections_follow_the_buttons_in_order(self, mock_dependencies):
        rows = self._rows(mock_dependencies)
        app = create_app_with_mocks(mock_dependencies)
        app._build_menu()

        builder = mock_dependencies["builder_instance"]
        assert [c.args for c in builder.build_hook_items.call_args_list] == [
            (app._claude, "Claude Code"), (app._codex, "Codex"),
            (app._antigravity, "Antigravity"), (app._cursor, "Cursor"),
        ]
        menu = cast(MockMenu, app.menu)
        assert menu._clear_called
        assert menu._items == [
            *(app._show_items[key] for key in self.ORDER),
            None, rows["Claude Code"], None, rows["Codex"], None, rows["Antigravity"],
            None, rows["Cursor"], None, rows["OpenCode"],
            None, app._refresh_item, app._settings_item, None, app._quit_item,
        ]

    def test_buttons_of_missing_apps_are_hidden(self, mock_dependencies):
        app = create_app_with_mocks(mock_dependencies)
        app._needs_refresh = False
        with patch("coding_agent_status_bar.app.core.installed_apps",
                   return_value=frozenset({"codex", "claude"})):
            app._ui_refresh(None)
        # Found while running, without a restart.
        items = cast(MockMenu, app.menu)._items
        assert items[:3] == [app._show_items["claude"], app._show_items["codex"], None]
        assert not app._needs_refresh

    @pytest.mark.parametrize("show", [True, False])
    def test_your_choice_for_a_button_wins(self, mock_dependencies, show):
        app = create_app_with_mocks(mock_dependencies)
        app._choices = {"show_cursor": show}
        # Installed exactly when you turned it off.
        installed = frozenset() if show else frozenset({"cursor"})
        with patch("coding_agent_status_bar.app.core.installed_apps", return_value=installed):
            app._ui_refresh(None)
        assert (app._show_items["cursor"] in cast(MockMenu, app.menu)._items) is show

    @pytest.mark.parametrize("installed,running,shown", [
        (True, False, True), (False, True, True), (True, True, True), (False, False, False),
    ])
    def test_opencode_shows_while_installed_or_running(
        self, mock_dependencies, installed, running, shown,
    ):
        from coding_agent_status_bar.core.models import State

        rows = self._rows(mock_dependencies)
        app = create_app_with_mocks(mock_dependencies)
        app._installed = frozenset({"opencode"} if installed else ())
        app._state = State(connected=running)
        app._build_menu()
        assert (rows["OpenCode"] in cast(MockMenu, app.menu)._items) is shown


class TestClickToFocus:
    """Clicking a session's row brings the app it runs in to the front."""

    HANDLERS = "coding_agent_status_bar.app.handlers"

    @pytest.fixture
    def app(self, mock_dependencies):
        app = create_app_with_mocks(mock_dependencies)
        app._tell = MagicMock()
        return app

    def _click(self, app, host, session=None, installed=("codex",), failing=()):
        """Click a Codex row. Returns what was opened, or None if it can't be clicked."""
        from coding_agent_status_bar.core.apps import APPS_BY_KEY

        app._installed = frozenset(installed)
        callback = app._on_select(APPS_BY_KEY["codex"])(session)
        if callback is None:
            return None

        def run(command, **kwargs):
            if command[-1] in failing:
                raise subprocess.CalledProcessError(1, command)

        with patch(f"{self.HANDLERS}.subprocess.run", side_effect=run) as opened, \
             patch(f"{self.HANDLERS}.host_app", return_value=host) as find:
            callback(None)
        if session is not None:
            find.assert_called_once_with(session.pid, session.updated)
        return [c.args[0][1:] for c in opened.call_args_list]

    @staticmethod
    def _session(host="Ghostty"):
        session = hook_session()
        session.pid, session.updated, session.host = 123, 5.0, host
        return session

    @property
    def _ghostty(self):
        from coding_agent_status_bar.core.processes import Host

        return Host("Ghostty", "/Applications/Ghostty.app")

    @pytest.mark.parametrize("installed", [(), ("codex",)])
    def test_brings_the_host_forward(self, app, installed):
        opened = self._click(app, self._ghostty, self._session(), installed)
        assert opened == [["/Applications/Ghostty.app"]]
        app._tell.assert_not_called()

    def test_falls_back_to_the_desktop_app(self, app):
        assert self._click(app, None, self._session("")) == [["-b", "com.openai.codex"]]
        # Also when the process ended, or its app went away, after the menu was drawn.
        assert self._click(app, None, self._session()) == [["-b", "com.openai.codex"]]
        opened = self._click(app, self._ghostty, self._session(),
                             failing=["/Applications/Ghostty.app"])
        assert opened == [["/Applications/Ghostty.app"], ["-b", "com.openai.codex"]]
        app._tell.assert_not_called()

    def test_not_clickable_with_nothing_to_show(self, app):
        assert self._click(app, None, self._session(""), installed=["claude"]) is None
        assert self._click(app, None, None, installed=["claude"]) is None

    def test_a_click_that_fails_says_so(self, app):
        self._click(app, None, self._session(), installed=[], failing=["com.openai.codex"])
        app._tell.assert_called_once()

    def test_idle_row_shows_the_desktop_app(self, app):
        assert self._click(app, None, None) == [["-b", "com.openai.codex"]]

    def test_notification_click_reads_with_the_lock(self, app, tmp_path, monkeypatch):
        """It runs on the main thread while the monitor thread adds sessions it sent."""
        from coding_agent_status_bar.core import settings

        monkeypatch.setattr(settings, "settings_file", lambda: tmp_path / "settings.json")
        unlocked = []
        gone = self._session()
        app._show_session = MagicMock()
        app._notified = Guarded(app._state_lock, unlocked, {"codex:gone": gone})
        app._turned_on = Guarded(app._state_lock, unlocked)
        app._on_notification_click("codex:gone")
        assert app._show_session.call_args.args[1] is gone
        app._on_setting_changed("notify_done", True)
        assert "notify_done" in app._turned_on
        assert unlocked == []

    def test_notification_click_does_the_same(self, app):
        from coding_agent_status_bar.core.models import HookState

        app._show_session = MagicMock()
        session, gone = self._session(), self._session()
        app._codex = HookState(running=True, sessions=[session])
        app._notified = {"codex:gone": gone}
        for event_id, expected in (
            ("codex:ses", session), ("codex:gone", gone), ("codex:unknown", None),
        ):
            app._on_notification_click(event_id)
            app_clicked, clicked = app._show_session.call_args.args
            assert app_clicked.key == "codex" and clicked is expected
        app._show_session.reset_mock()
        app._on_notification_click("other:ses")
        app._show_session.assert_not_called()


# =============================================================================
# Group 8: Update Title - Default (1 test - unchanged)
# =============================================================================


class TestUpdateTitleDefault:
    """Tests for neutral offline and idle labels."""

    @pytest.mark.parametrize(
        "state_config",
        [
            {"state": None},  # No state
            {"connected": False},  # Not connected
            {"connected": True, "empty_parts": True},  # Connected but no data
        ],
    )
    def test_update_title_default(self, mock_dependencies, state_config):
        """Should distinguish disconnected state from connected without sessions."""
        from coding_agent_status_bar.core.models import State

        app = create_app_with_mocks(mock_dependencies)

        if "state" in state_config:
            app._state = None
        elif state_config.get("connected") is False:
            app._state = State(connected=False)
        elif state_config.get("empty_parts"):
            app._state = State(connected=True)

        app._update_title()

        title = get_title(app)
        expected = "Agents idle" if app._state and app._state.connected else "Agents offline"
        assert title == expected


# =============================================================================
# Group 9: Update Title - Permission (2 → 1 test)
# =============================================================================


class TestUpdateTitlePermission:
    """Tests for approval detection in StatusBarApp._update_title"""

    @pytest.mark.parametrize(
        "tool_name,pending,expected_lock",
        [
            ("Approval required", True, True),
            ("bash", False, False),
            (None, False, False),
        ],
    )
    def test_update_title_permission_full(
        self, mock_dependencies, tool_name, pending, expected_lock
    ):
        """A pending approval from the plugin takes priority over busy status."""
        from coding_agent_status_bar.core.models import (
            State,
            Instance,
            Agent,
            Tool,
            SessionStatus,
        )

        app = create_app_with_mocks(mock_dependencies)

        if tool_name:
            tool = Tool(name=tool_name, permission_pending=pending)
            tools = [tool]
        else:
            tools = []

        agent = Agent(
            id="1",
            title="test",
            dir=".",
            full_dir="/test",
            status=SessionStatus.BUSY,
            tools=tools,
        )
        instance = Instance(port=1234, agents=[agent])
        app._state = State(instances=[instance], connected=True)

        app._update_title()

        title = get_title(app)
        assert title == ("OpenCode: approval" if expected_lock else "OpenCode working")


# =============================================================================
# Group 10: Update Title - Idle (1 test - unchanged)
# =============================================================================


class TestNativeStatusTitle:
    @pytest.mark.parametrize(
        "roots,children,idle,approval,question,connected,title,symbol",
        [
            (0, 0, False, False, False, False, "Agents offline", "terminal"),
            (0, 0, False, False, False, True, "Agents idle", "terminal"),
            (0, 0, True, False, False, True, "Done", "checkmark.circle"),
            (1, 2, True, False, False, True, "OpenCode working", "terminal"),
            (2, 2, False, False, False, True, "2 working", "terminal"),
            (0, 2, True, False, False, True, "OpenCode working", "terminal"),
            (1, 1, False, True, False, True, "OpenCode: approval", "hand.raised"),
            (1, 1, False, False, True, True, "OpenCode: answer", "questionmark.circle"),
            (2, 1, False, True, True, True, "OpenCode needs attention", "exclamationmark.circle"),
            (0, 1, False, True, True, False, "Agents offline", "terminal"),
        ],
    )
    def test_native_status(
        self, mock_dependencies, roots, children, idle, approval, question,
        connected, title, symbol,
    ):
        """Use native colors; child attention wins without inflating counts."""
        from coding_agent_status_bar.core.models import Agent, Instance, SessionStatus, State, Tool

        app = create_app_with_mocks(mock_dependencies)
        agents = [
            Agent(
                id=str(i), title="Session", dir=".", full_dir="/test",
                status=SessionStatus.BUSY,
                parent_id="root" if i >= roots else None,
            )
            for i in range(roots + children)
        ]
        if idle:
            agents.append(Agent(
                id="idle", title="Recent session", dir=".", full_dir="/test",
                status=SessionStatus.IDLE,
            ))
        if approval:
            agents[-1].tools = [Tool(name="bash", permission_pending=True)]
        if question:
            agents[-1].has_pending_ask_user = True
        app._state = State(instances=[Instance(port=1234, agents=agents)], connected=connected)

        native = MagicMock()
        with patch.dict(sys.modules, {"AppKit": native}):
            # Before rumps creates the status item, only the plain title is set.
            app._update_title()
            assert app.title == title
            native.NSColor.assert_not_called()
            assert native.mock_calls == []

            app._nsapp = MagicMock()
            button = app._nsapp.nsstatusitem.button.return_value
            app._update_title()

        assert native.NSAttributedString.mock_calls == []
        assert native.NSFont.mock_calls == []
        button.setAttributedTitle_.assert_not_called()
        native.NSImage.imageWithSystemSymbolName_accessibilityDescription_.assert_called_once_with(symbol, title)
        native.NSImage.imageWithSystemSymbolName_accessibilityDescription_.return_value.copy.assert_called_once_with()
        image = native.NSImage.imageWithSystemSymbolName_accessibilityDescription_.return_value.copy.return_value
        image.setSize_.assert_called_once_with((16, 16))
        if connected and (approval or question):
            colored = native.NSImage.alloc.return_value.initWithSize_.return_value
            native.NSImage.alloc.return_value.initWithSize_.assert_called_once_with((16, 16))
            colored.lockFocus.assert_called_once()
            image.drawInRect_fromRect_operation_fraction_.assert_called_once_with(
                ((0, 0), (16, 16)), native.NSZeroRect,
                native.NSCompositingOperationSourceOver, 1.0,
            )
            native.NSColor.systemYellowColor.return_value.set.assert_called_once()
            native.NSRectFillUsingOperation.assert_called_once_with(
                ((0, 0), (16, 16)), native.NSCompositingOperationSourceIn,
            )
            colored.unlockFocus.assert_called_once()
            colored.setTemplate_.assert_called_once_with(False)
            image = colored
        else:
            assert native.NSColor.mock_calls == []
            image.setTemplate_.assert_called_once_with(True)
            native.NSImage.alloc.assert_not_called()
            image.drawInRect_fromRect_operation_fraction_.assert_not_called()
            native.NSRectFillUsingOperation.assert_not_called()
        button.setTitle_.assert_called_once_with(title)
        button.setImagePosition_.assert_called_once_with(native.NSImageLeft)
        button.setImage_.assert_called_once_with(image)
        button.setContentTintColor_.assert_called_once_with(None)
        button.setAccessibilityLabel_.assert_called_once_with(f"Agents: {title}")
        button.setNeedsDisplay_.assert_called_once_with(True)
        assert app.title == title

    def test_missing_symbol_clears_image_preserving_text(self, mock_dependencies):
        app = create_app_with_mocks(mock_dependencies)
        app._nsapp = MagicMock()
        native = MagicMock()
        native.NSImage.imageWithSystemSymbolName_accessibilityDescription_.return_value = None
        with patch.dict(sys.modules, {"AppKit": native}):
            app._update_title()
        title = get_title(app)
        assert title == "Agents offline"
        native.NSImage.imageWithSystemSymbolName_accessibilityDescription_.assert_called_once_with("terminal", title)
        assert native.NSAttributedString.mock_calls == []
        assert native.NSColor.mock_calls == []
        assert native.NSFont.mock_calls == []
        native.NSImage.alloc.assert_not_called()
        native.NSRectFillUsingOperation.assert_not_called()
        button = app._nsapp.nsstatusitem.button.return_value
        button.setAttributedTitle_.assert_not_called()
        button.setTitle_.assert_called_once_with(title)
        button.setImage_.assert_called_once_with(None)
        button.setImagePosition_.assert_called_once_with(native.NSImageLeft)
        button.setContentTintColor_.assert_called_once_with(None)
        button.setAccessibilityLabel_.assert_called_once_with(f"Agents: {title}")
        button.setNeedsDisplay_.assert_called_once_with(True)


class TestUpdateTitleIdle:
    """Tests for idle instances in StatusBarApp._update_title"""

    @pytest.mark.parametrize(
        "idle_count", [2, 1, 0],
    )
    def test_update_title_idle_instances(
        self, mock_dependencies, idle_count
    ):
        """Empty instances must not dilute the busy status."""
        from coding_agent_status_bar.core.models import (
            State,
            Instance,
            Agent,
            SessionStatus,
        )

        app = create_app_with_mocks(mock_dependencies)

        # Create busy instance
        busy_agent = Agent(
            id="busy-1",
            title="Busy",
            dir=".",
            full_dir="/test",
            status=SessionStatus.BUSY,
        )
        busy_instance = Instance(port=1234, agents=[busy_agent])

        # Create idle instances
        idle_instances = [Instance(port=1235 + i, agents=[]) for i in range(idle_count)]

        app._state = State(
            instances=[busy_instance] + idle_instances,
            connected=True,
        )

        app._update_title()

        title = get_title(app)
        assert title == "OpenCode working"


def hook_session(sid="ses", status="BUSY", permission=False, question=False):
    """A Codex or Claude Code session as read from its status file."""
    from coding_agent_status_bar.core.models import Agent, SessionStatus, Tool

    return Agent(
        id=sid, title="project", dir="project", full_dir="/work/project",
        status=getattr(SessionStatus, status),
        tools=[Tool(name="Approval required", permission_pending=True)] if permission else [],
        has_pending_ask_user=question,
    )


def opencode_state(*statuses, connected=True, question=False):
    """An OpenCode state with one root session per status; "SUB" adds a working sub-agent."""
    from coding_agent_status_bar.core.models import Agent, Instance, SessionStatus, State

    agents = [
        Agent(
            id=str(i), title="Session", dir=".", full_dir="/test",
            status=SessionStatus.BUSY if status == "SUB" else getattr(SessionStatus, status),
            parent_id="0" if status == "SUB" else None,
        )
        for i, status in enumerate(statuses)
    ]
    if question:
        agents[-1].has_pending_ask_user = True
    return State(instances=[Instance(port=-1, agents=agents)], connected=connected)


class TestCombinedStatus:
    """One status for all apps together, naming the app when only one needs you, or when only one
    session is working."""

    @pytest.mark.parametrize("short,position", [
        ("OpenCode", 0), ("Codex", 1), ("Claude", 2), ("Cursor", 3), ("Antigravity", 4),
    ])
    @pytest.mark.parametrize("permission,question,ending,symbol", [
        (True, False, ": approval", "hand.raised"),
        (False, True, ": answer", "questionmark.circle"),
        (True, True, " needs attention", "exclamationmark.circle"),
    ])
    def test_the_only_app_that_needs_you_is_named(
        self, mock_dependencies, short, position, permission, question, ending, symbol,
    ):
        from coding_agent_status_bar.app.core import status_for
        from coding_agent_status_bar.core.models import HookState, Instance, State

        def state(index, **kwargs):
            # Two sessions, since it's apps that count, not sessions.
            sessions = [hook_session(f"{index}-{n}", **kwargs) for n in range(2)]
            if index == 0:
                return State(connected=True, instances=[Instance(port=-1, agents=sessions)])
            return HookState(running=True, sessions=sessions)

        waiting = {"permission": permission, "question": question}
        states = [state(i, **(waiting if i == position else {})) for i in range(5)]
        assert status_for(*states) == (f"{short}{ending}", symbol, True)

        other = (position + 1) % 5
        states[other] = state(other, permission=True)
        assert status_for(*states) == ("Needs attention", "exclamationmark.circle", True)

    @pytest.mark.parametrize(
        "opencode,codex_running,codex,title,symbol,attention",
        [
            # Neither app running
            (None, False, [], "Agents offline", "terminal", False),
            (opencode_state(connected=False), False, [("BUSY", False)],
             "Agents offline", "terminal", False),
            # Idle, or one idle and the other not running
            (opencode_state(), False, [], "Agents idle", "terminal", False),
            (None, True, [], "Agents idle", "terminal", False),
            (opencode_state(), True, [], "Agents idle", "terminal", False),
            # One session working shows its app's name
            (None, True, [("BUSY", False)], "Codex working", "terminal", False),
            (opencode_state("BUSY"), True, [], "OpenCode working", "terminal", False),
            (opencode_state("IDLE"), True, [("BUSY", False)], "Codex working", "terminal", False),
            # Sessions add up across both apps; sub-agents don't count
            (opencode_state("BUSY", "SUB", "SUB"), True, [],
             "OpenCode working", "terminal", False),
            (opencode_state("IDLE", "SUB"), True, [], "OpenCode working", "terminal", False),
            (opencode_state("BUSY"), True, [("BUSY", False)], "2 working", "terminal", False),
            (opencode_state("IDLE"), True, [("BUSY", False)] * 2, "2 working", "terminal", False),
            (opencode_state("BUSY", "SUB"), True, [("BUSY", False)] * 2,
             "3 working", "terminal", False),
            # Done in either app, nothing working
            (opencode_state("IDLE"), True, [], "Done", "checkmark.circle", False),
            (None, True, [("IDLE", False)], "Done", "checkmark.circle", False),
            # Attention wins over working, from either app
            (opencode_state("BUSY"), True, [("BUSY", True)],
             "Codex: approval", "hand.raised", True),
            (opencode_state("BUSY", question=True), True, [("BUSY", False)],
             "OpenCode: answer", "questionmark.circle", True),
            (opencode_state("BUSY", question=True), True, [("BUSY", True)],
             "Needs attention", "exclamationmark.circle", True),
            # A Codex that isn't running contributes nothing
            (opencode_state("IDLE"), False, [("BUSY", True)], "Done", "checkmark.circle", False),
        ],
    )
    def test_status(self, mock_dependencies, opencode, codex_running, codex, title, symbol,
                    attention):
        from coding_agent_status_bar.app.core import status_for
        from coding_agent_status_bar.core.models import HookState

        state = HookState(running=codex_running, sessions=[
            hook_session(str(i), status, permission)
            for i, (status, permission) in enumerate(codex)
        ])
        assert status_for(opencode, state) == (title, symbol, attention)

    @pytest.mark.parametrize(
        "codex,claude_running,claude,title,symbol,attention",
        [
            # Claude Code alone decides offline or idle, like Codex
            ([], False, [], "Agents offline", "terminal", False),
            ([], True, [], "Agents idle", "terminal", False),
            ([], False, [("BUSY", False, False)], "Agents offline", "terminal", False),
            # Sessions add up across all three apps
            ([], True, [("BUSY", False, False)], "Claude working", "terminal", False),
            ([("BUSY", False)], True, [("BUSY", False, False)] * 2,
             "4 working", "terminal", False),
            ([], True, [("IDLE", False, False)], "Done", "checkmark.circle", False),
            # Claude Code can wait for an answer, and its attention wins over working
            ([("BUSY", False)], True, [("BUSY", False, True)],
             "Claude: answer", "questionmark.circle", True),
            ([], True, [("BUSY", True, False)], "Claude: approval", "hand.raised", True),
            ([("BUSY", True)], True, [("BUSY", False, True)],
             "Needs attention", "exclamationmark.circle", True),
        ],
    )
    def test_claude_code_joins_the_status(
        self, mock_dependencies, codex, claude_running, claude, title, symbol, attention,
    ):
        from coding_agent_status_bar.app.core import status_for
        from coding_agent_status_bar.core.models import HookState

        codex_state = HookState(running=bool(codex), sessions=[
            hook_session(f"c{i}", status, permission)
            for i, (status, permission) in enumerate(codex)
        ])
        claude_state = HookState(running=claude_running, sessions=[
            hook_session(f"a{i}", status, permission, question)
            for i, (status, permission, question) in enumerate(claude)
        ])
        opencode = opencode_state("BUSY") if title == "4 working" else None
        assert status_for(opencode, codex_state, claude_state) == (title, symbol, attention)

    @pytest.mark.parametrize(
        "running,cursor,title,symbol",
        [
            # Cursor alone decides offline or idle, like Codex and Claude Code
            (False, [], "Agents offline", "terminal"),
            (True, [], "Agents idle", "terminal"),
            (True, ["BUSY"], "Cursor working", "terminal"),
            (True, ["BUSY", "IDLE"], "Cursor working", "terminal"),
            (True, ["BUSY", "BUSY"], "2 working", "terminal"),
            (True, ["IDLE"], "Done", "checkmark.circle"),
            # Sessions add up across all apps
            (True, ["BUSY", "BUSY", "IDLE"], "3 working", "terminal"),
        ],
    )
    def test_cursor_joins_the_status(self, mock_dependencies, running, cursor, title, symbol):
        from coding_agent_status_bar.app.core import status_for, status_summary
        from coding_agent_status_bar.core.models import HookState

        cursor_state = HookState(running=running, sessions=[
            hook_session(f"r{i}", status) for i, status in enumerate(cursor)
        ])
        claude = HookState(running=True, sessions=[hook_session("a")]) if title == "3 working" else None
        assert status_for(None, None, claude, cursor_state) == (title, symbol, False)
        assert f"Cursor sessions: {len(cursor) if running else 0}," in status_summary(
            None, None, claude, cursor_state
        )

    def test_codex_approval_turns_icon_yellow(self, mock_dependencies):
        from coding_agent_status_bar.core.models import HookState, State

        app = create_app_with_mocks(mock_dependencies)
        app._state = State(connected=True)
        app._codex = HookState(running=True, sessions=[hook_session(permission=True)])
        app._nsapp = MagicMock()
        native = MagicMock()
        with patch.dict(sys.modules, {"AppKit": native}):
            app._update_title()

        title = "Codex: approval"
        assert app.title == title
        native.NSImage.imageWithSystemSymbolName_accessibilityDescription_.assert_called_once_with(
            "hand.raised", title
        )
        native.NSColor.systemYellowColor.return_value.set.assert_called_once()
        button = app._nsapp.nsstatusitem.button.return_value
        button.setTitle_.assert_called_once_with(title)
        button.setAccessibilityLabel_.assert_called_once_with(f"Agents: {title}")


class TestSettings:
    """The Settings button and the switches in its window."""

    @pytest.fixture
    def saved(self, tmp_path, monkeypatch):
        from coding_agent_status_bar.core import settings

        path = tmp_path / "settings.json"
        monkeypatch.setattr(settings, "settings_file", lambda: path)
        return path

    def test_settings_button_sits_above_quit(self, mock_dependencies):
        app = create_app_with_mocks(mock_dependencies)
        assert app._settings_item.title == "Settings…"
        assert app._settings_item.callback == app._open_settings
        assert app._settings_item._menuitem.setImage_.call_args.args[0].isTemplate()
        app._build_menu()
        items = cast(MockMenu, app.menu)._items
        assert items[-4:] == [app._refresh_item, app._settings_item, None, app._quit_item]

    def test_turned_off_parts_leave_the_dropdown(self, mock_dependencies):
        from coding_agent_status_bar.core.models import HookState

        codex_rows = [MockMenuItem("Codex")]
        builder = mock_dependencies["builder_instance"]
        builder.build_dynamic_items.return_value = [MockMenuItem("OpenCode")]
        builder.build_hook_items.side_effect = (
            lambda state, name, on_select: codex_rows if name == "Codex" and state else []
        )
        app = create_app_with_mocks(mock_dependencies)
        app._codex = HookState(running=True)
        app._settings = {
            **app._settings, "show_opencode": False, "show_codex": False,
            "show_claude": False, "show_cursor": False, "show_antigravity": False,
            "opencode": False, "codex": False,
            "refresh": False,
        }
        app._build_menu()
        builder.build_dynamic_items.assert_not_called()
        assert all(c.args[0] is None for c in builder.build_hook_items.call_args_list)
        assert cast(MockMenu, app.menu)._items == [app._settings_item, None, app._quit_item]

        app._settings = {**app._settings, "codex": True}
        app._build_menu()
        assert cast(MockMenu, app.menu)._items == [
            *codex_rows, None, app._settings_item, None, app._quit_item,
        ]

    def test_turned_off_apps_leave_the_menu_bar(self, mock_dependencies):
        from coding_agent_status_bar.core.models import HookState

        app = create_app_with_mocks(mock_dependencies)
        app._codex = HookState(running=True, sessions=[hook_session()])
        app._update_title()
        assert get_title(app) == "Codex working"
        app._settings = {**app._settings, "codex": False}
        app._update_title()
        assert get_title(app) == "Agents offline"

    def test_switch_change_is_saved_and_shown(self, mock_dependencies, saved):
        from coding_agent_status_bar.core.settings import load_choices

        app = create_app_with_mocks(mock_dependencies)
        app._settings_window = MagicMock()
        app._build_menu = MagicMock()
        app._update_title = MagicMock()
        app._on_setting_changed("refresh", False)
        assert app._settings["refresh"] is False
        assert json.loads(saved.read_text())["refresh"] is False
        assert load_choices() == {"refresh": False}
        assert app._settings_window.update.call_args.args[0]["refresh"] is False
        app._build_menu.assert_called_once_with()
        app._update_title.assert_called_once_with()

    def test_failing_to_save_still_applies_the_change(self, mock_dependencies):
        app = create_app_with_mocks(mock_dependencies)
        app._build_menu = MagicMock()
        app._update_title = MagicMock()
        app._tell = MagicMock()
        with patch("coding_agent_status_bar.app.handlers.save_choices",
                   side_effect=OSError("Read-only")), \
             patch("coding_agent_status_bar.app.handlers.error") as log_error:
            app._on_setting_changed("codex", False)
        log_error.assert_called_once()
        app._tell.assert_called_once()
        assert app._settings["codex"] is False
        app._build_menu.assert_called_once_with()

    def test_window_is_made_once(self, mock_dependencies):
        app = create_app_with_mocks(mock_dependencies)
        with patch("coding_agent_status_bar.app.handlers.SettingsWindow") as window_class:
            app._open_settings(None)
            app._open_settings(None)
        window_class.assert_called_once_with(app._on_setting_changed)
        assert window_class.return_value.show.call_count == 2
        # The switches show their real state each time it opens.
        assert window_class.return_value.update.call_count == 2

    def test_special_switches_change_the_mac_not_the_settings_file(
        self, mock_dependencies, saved, monkeypatch,
    ):
        handlers = sys.modules["coding_agent_status_bar.app.handlers"]
        login = handlers.login_item
        monkeypatch.setattr(login, "set_login_item", MagicMock())
        monkeypatch.setattr(login, "login_state", lambda app_path: "blocked")
        monkeypatch.setattr(handlers, "own_app_path", lambda: "/Apps/Status.app")
        monkeypatch.setattr(handlers, "set_auto_launch", MagicMock())
        monkeypatch.setattr(handlers, "auto_launches", lambda: False)
        app = create_app_with_mocks(mock_dependencies)
        app._settings_window = MagicMock()

        app._on_setting_changed("login_item", True)
        login.set_login_item.assert_called_once_with(True, "/Apps/Status.app")
        values = app._settings_window.update.call_args
        # The switch shows what macOS will do, not what was clicked.
        assert values.args[0]["login_item"] is False and values.kwargs["login_blocked"] is True
        assert values.args[0]["auto_launch"] is False

        app._on_setting_changed("auto_launch", True)
        handlers.set_auto_launch.assert_called_once_with(True)
        assert not saved.exists() and app._choices == {}

    def test_switch_that_cannot_be_changed_says_so(self, mock_dependencies, monkeypatch):
        handlers = sys.modules["coding_agent_status_bar.app.handlers"]
        monkeypatch.setattr(handlers, "set_auto_launch", MagicMock(side_effect=OSError("Read-only")))
        app = create_app_with_mocks(mock_dependencies)
        app._tell = MagicMock()
        app._on_setting_changed("auto_launch", False)
        app._tell.assert_called_once()

    def test_open_window_follows_changes_made_elsewhere(self, mock_dependencies):
        app = create_app_with_mocks(mock_dependencies)
        app._settings_window = MagicMock()
        app._settings_window.is_visible.return_value = False
        app._ui_refresh(None)
        app._settings_window.update.assert_not_called()
        app._settings_window.is_visible.return_value = True
        app._ui_refresh(None)
        app._settings_window.update.assert_called_once()

    @pytest.mark.parametrize("key,enabled,permission,asks", [
        ("notify_done", True, "not asked", True),
        ("notify_attention", True, "denied", True),  # macOS answers without showing anything
        ("notify_done", True, "allowed", False),
        ("notify_done", False, "not asked", False),
        ("refresh", True, "not asked", False),
    ])
    def test_permission_is_asked_when_a_notification_is_turned_on(
        self, mock_dependencies, saved, key, enabled, permission, asks,
    ):
        app = create_app_with_mocks(mock_dependencies)
        app._notifier = MagicMock(permission=permission)
        app._on_setting_changed(key, enabled)
        assert app._notifier.ask.called is asks

    def test_starting_never_asks_for_permission(self, mock_dependencies, saved):
        """Even with a switch on, such as after macOS forgot your answer."""
        saved.write_text(json.dumps({"version": 2, "notify_attention": True}))
        with patch("coding_agent_status_bar.app.core.Notifier") as notifier:
            app = create_app_with_mocks(mock_dependencies)
        assert app._settings["notify_attention"] is True
        notifier.return_value.ask.assert_not_called()

    @pytest.mark.parametrize("on,permission,denied,unanswered", [
        (True, "not asked", False, True), (False, "not asked", False, False),
        (True, "denied", True, False), (True, "allowed", False, False),
    ])
    def test_window_says_what_macos_allows(
        self, mock_dependencies, on, permission, denied, unanswered,
    ):
        app = create_app_with_mocks(mock_dependencies)
        app._notifier = MagicMock(permission=permission)
        app._settings = {**app._settings, "notify_done": on}
        app._settings_window = MagicMock()
        app._update_settings_window()
        shown = app._settings_window.update.call_args.kwargs
        assert shown["notifications_denied"] is denied
        assert shown["notifications_unanswered"] is unanswered

    def test_window_failure_is_logged(self, mock_dependencies):
        app = create_app_with_mocks(mock_dependencies)
        with patch("coding_agent_status_bar.app.handlers.SettingsWindow",
                   side_effect=RuntimeError("No AppKit")), \
             patch("coding_agent_status_bar.app.handlers.error") as log_error:
            app._open_settings(None)
        log_error.assert_called_once()


# =============================================================================
# Group 12: Main (1 test - unchanged)
# =============================================================================


class TestMain:
    """Tests for main() entry point"""

    def test_main_creates_and_runs_app(self, mock_dependencies):
        """Should create StatusBarApp instance and call run()."""
        from coding_agent_status_bar.app import main, StatusBarApp

        with (
            patch.object(StatusBarApp, "_run_monitor_loop"),
            patch.object(StatusBarApp, "run") as mock_run,
            patch("coding_agent_status_bar.app.core.setup_logging") as setup_logging,
        ):
            main()

            mock_run.assert_called_once()
            # Importing the app doesn't start logging, so starting it must.
            setup_logging.assert_called_once_with()


# =============================================================================
# Group 14: Monitor Loop (4 → 2 tests)
# =============================================================================


@pytest.mark.xdist_group(name="app_monitor_loop")
class TestMonitorLoop:
    """Tests for StatusBarApp._run_monitor_loop"""

    @staticmethod
    def _run(app, results, codex=None, claude=None, cursor=None, antigravity=None):
        """Run the loop over a scripted sequence of states or exceptions."""
        from coding_agent_status_bar.core.models import HookState

        remaining = list(results)
        codex_remaining = list(codex or [HookState()] * len(remaining))
        claude_remaining = list(claude or [HookState()] * len(remaining))
        cursor_remaining = list(cursor or [HookState()] * len(remaining))
        antigravity_remaining = list(antigravity or [HookState()] * len(remaining))
        refreshes = []

        def read():
            if len(remaining) == 1:
                app._running = False
            item = remaining.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        def wait(_):
            refreshes.append(app._needs_refresh)
            app._needs_refresh = False

        with (
            patch("coding_agent_status_bar.app.core.read_bridge_state", side_effect=read),
            patch("coding_agent_status_bar.app.core.read_codex_state",
                  side_effect=lambda: codex_remaining.pop(0)),
            patch("coding_agent_status_bar.app.core.read_claude_state",
                  side_effect=lambda: claude_remaining.pop(0)),
            patch("coding_agent_status_bar.app.core.read_cursor_state",
                  side_effect=lambda: cursor_remaining.pop(0)),
            patch("coding_agent_status_bar.app.core.read_antigravity_state",
                  side_effect=lambda: antigravity_remaining.pop(0)),
            patch.object(app._wake, "wait", side_effect=wait),
        ):
            app._running = True
            app._run_monitor_loop()
        return refreshes

    @staticmethod
    def _state(status, updated, title="Private title"):
        from coding_agent_status_bar.core.models import Agent, Instance, SessionStatus, State

        agent = Agent(
            id="ses_1", title=title, dir="p", full_dir="/private/p",
            status=getattr(SessionStatus, status),
        )
        return State(instances=[Instance(port=-1, agents=[agent])], connected=True, updated=updated)

    def test_logs_and_redraws_only_when_status_changes(self, mock_dependencies):
        app = create_app_with_mocks(mock_dependencies)
        states = [
            self._state("BUSY", 1), self._state("BUSY", 2), self._state("BUSY", 3),
            self._state("IDLE", 4), self._state("IDLE", 5),
        ]
        refreshes = self._run(app, states)

        assert app._state is states[-1]
        # Timestamps alone never trigger a redraw.
        assert refreshes == [True, False, False, True, False]
        changes = [
            c.args[0] for c in mock_dependencies["info"].call_args_list
            if c.args[0].startswith("Status changed")
        ]
        assert changes == [
            "Status changed: OpenCode working (OpenCode sessions: 1, Codex sessions: 0, "
            "Claude Code sessions: 0, Cursor sessions: 0, Antigravity sessions: 0, working: 1, needing attention: 0)",
            "Status changed: Done (OpenCode sessions: 1, Codex sessions: 0, "
            "Claude Code sessions: 0, Cursor sessions: 0, Antigravity sessions: 0, working: 0, needing attention: 0)",
        ]
        # Nothing identifying a session is written to the log.
        logged = str(mock_dependencies["info"].call_args_list)
        assert "Private title" not in logged and "/private/p" not in logged
        assert "State updated" not in logged

    def test_hook_app_changes_redraw_and_log_without_paths(self, mock_dependencies):
        from coding_agent_status_bar.core.models import HookState

        app = create_app_with_mocks(mock_dependencies)

        def busy(question=False):
            return HookState(running=True, sessions=[hook_session(question=question)])

        idle = HookState(running=True)
        refreshes = self._run(
            app,
            [self._state("BUSY", i) for i in range(6)],
            codex=[HookState(), busy(), busy(), idle, idle, idle],
            claude=[HookState(), HookState(), HookState(), busy(), busy(question=True), idle],
            cursor=[HookState()] * 5 + [busy()],
        )
        assert app._codex is not None and app._codex.running
        assert app._claude is not None and not app._claude.sessions
        assert app._cursor is not None and app._cursor.sessions
        assert refreshes == [True, True, False, True, True, True]
        changes = [
            c.args[0] for c in mock_dependencies["info"].call_args_list
            if c.args[0].startswith("Status changed")
        ]
        assert changes == [
            "Status changed: OpenCode working (OpenCode sessions: 1, Codex sessions: 0, "
            "Claude Code sessions: 0, Cursor sessions: 0, Antigravity sessions: 0, working: 1, needing attention: 0)",
            "Status changed: 2 working (OpenCode sessions: 1, Codex sessions: 1, "
            "Claude Code sessions: 0, Cursor sessions: 0, Antigravity sessions: 0, working: 2, needing attention: 0)",
            "Status changed: 2 working (OpenCode sessions: 1, Codex sessions: 0, "
            "Claude Code sessions: 1, Cursor sessions: 0, Antigravity sessions: 0, working: 2, needing attention: 0)",
            "Status changed: Claude: answer (OpenCode sessions: 1, Codex sessions: 0, "
            "Claude Code sessions: 1, Cursor sessions: 0, Antigravity sessions: 0, working: 2, needing attention: 1)",
            "Status changed: 2 working (OpenCode sessions: 1, Codex sessions: 0, "
            "Claude Code sessions: 0, Cursor sessions: 1, Antigravity sessions: 0, working: 2, needing attention: 0)",
        ]
        assert "/work/project" not in str(mock_dependencies["info"].call_args_list)

        # Antigravity counts like the others, and can wait for an answer.
        self._run(app, [self._state("IDLE", 7)], antigravity=[busy(question=True)])
        assert app._antigravity is not None and app._antigravity.sessions
        assert mock_dependencies["info"].call_args_list[-2].args[0] == (
            "Status changed: Antigravity: answer (OpenCode sessions: 1, Codex sessions: 0, "
            "Claude Code sessions: 0, Cursor sessions: 0, Antigravity sessions: 1, working: 1, "
            "needing attention: 1)"
        )

    def test_session_resumed_in_another_process_redraws(self, mock_dependencies):
        """Its row would otherwise still bring the old process's app forward."""
        from coding_agent_status_bar.core.models import HookState, State

        def running_in(pid):
            session = hook_session()
            session.pid = pid
            return HookState(running=True, sessions=[session])

        app = create_app_with_mocks(mock_dependencies)
        refreshes = self._run(
            app, [State() for _ in range(3)], claude=[running_in(1), running_in(2), running_in(2)],
        )
        assert refreshes == [True, True, False]

    def test_title_change_redraws_menu_without_logging(self, mock_dependencies):
        app = create_app_with_mocks(mock_dependencies)
        refreshes = self._run(app, [
            self._state("BUSY", 1, "First"), self._state("BUSY", 2, "Renamed"),
        ])
        assert refreshes == [True, True]
        changes = [
            c for c in mock_dependencies["info"].call_args_list
            if c.args[0].startswith("Status changed")
        ]
        assert len(changes) == 1

    def test_each_reading_drains_its_own_autorelease_pool(self, mock_dependencies):
        """The loop's thread never ends, so what AppKit autoreleases there, such as when it
        looks for running apps, is freed only by a pool drained each time round."""
        import contextlib

        app = create_app_with_mocks(mock_dependencies)
        depth, entered, inside = [0], [], []

        @contextlib.contextmanager
        def pool():
            depth[0] += 1
            entered.append(1)
            try:
                yield
            finally:
                depth[0] -= 1

        app._notify = lambda: inside.append(depth[0])
        with patch("coding_agent_status_bar.app.core.objc.autorelease_pool", pool), \
             patch("coding_agent_status_bar.app.core.hook_fingerprint",
                   side_effect=lambda hooks: inside.append(depth[0]) or ()):
            self._run(app, [self._state("BUSY", 1), RuntimeError("x"), self._state("IDLE", 2)])
        assert len(entered) == 3
        # Two readings got as far as their fingerprints and notifications, all in a pool.
        assert inside == [1] * 10
        assert depth == [0]

    def test_repeated_errors_are_logged_once(self, mock_dependencies):
        app = create_app_with_mocks(mock_dependencies)
        self._run(app, [
            OSError("Unreadable"), OSError("Unreadable"), OSError("Unreadable"),
            self._state("BUSY", 1), OSError("Unreadable"), ValueError("Other"),
        ])
        messages = [c.args[0] for c in mock_dependencies["error"].call_args_list]
        assert messages == [
            "Monitor error: Unreadable",
            "Monitor error: Unreadable",
            "Monitor error: Other",
        ]


class TestNotifications:
    """What the monitor loop sends."""

    def _run(self, app, *readings):
        from coding_agent_status_bar.core.models import HookState, State

        app._notifier = MagicMock()
        TestMonitorLoop._run(
            app, [State() for _ in readings],
            claude=[HookState(running=True, sessions=sessions) for sessions in readings],
        )
        return [(c.args[0].id, c.args[0].text) for c in app._notifier.send.call_args_list]

    @staticmethod
    def _waiting(asked=1):
        session = hook_session(permission=True)
        session.asked = asked
        return session

    @staticmethod
    def _done(finished=1):
        session = hook_session(status="IDLE")
        session.finished = finished
        return session

    @pytest.mark.parametrize("settings,expected", [
        ({}, []),
        ({"notify_attention": True}, [("claude:ses", "Waiting for your approval in project")]),
        ({"notify_done": True}, [("claude:ses", "Done in project")]),
        ({"notify_attention": True, "notify_done": True},
         [("claude:ses", "Waiting for your approval in project"), ("claude:ses", "Done in project")]),
        ({"notify_attention": True, "notify_done": True, "claude": False}, []),
    ])
    def test_sends_only_what_is_turned_on(self, mock_dependencies, settings, expected):
        app = create_app_with_mocks(mock_dependencies)
        app._settings = {**app._settings, **settings}
        sent = self._run(app, [], [self._waiting()], [self._waiting()], [self._done()])
        assert sent == expected

    def test_turning_it_on_later_does_not_report_an_old_wait(self, mock_dependencies):
        app = create_app_with_mocks(mock_dependencies)
        assert self._run(app, [], [self._waiting()]) == []
        app._settings = {**app._settings, "notify_attention": True}
        assert self._run(app, [self._waiting()], [self._waiting(asked=2)]) == [
            ("claude:ses", "Waiting for your approval in project"),
        ]

    @pytest.mark.parametrize("key", ["notify_attention", "claude"])
    def test_a_wait_from_just_before_turning_it_on_is_not_reported(
        self, mock_dependencies, tmp_path, monkeypatch, key,
    ):
        from coding_agent_status_bar.core import settings

        monkeypatch.setattr(settings, "settings_file", lambda: tmp_path / "settings.json")
        app = create_app_with_mocks(mock_dependencies)
        app._settings = {**app._settings, "notify_attention": True}
        app._choices = {"notify_attention": True}
        assert self._run(app, []) == []
        now = time.time() * 1000
        app._on_setting_changed(key, True)
        assert self._run(app, [self._waiting(now - 500)], [self._waiting(now + 500)]) == [
            ("claude:ses", "Waiting for your approval in project"),
        ]
        assert app._notifier.send.call_args.args[0].time == now + 500

    def test_switches_and_clicked_sessions_are_read_with_the_lock(self, mock_dependencies):
        """The monitor thread decides what to send while the main thread changes the switches
        and reads the sessions it sent, for a click."""
        app = create_app_with_mocks(mock_dependencies)
        unlocked = []
        # _settings is replaced, never changed, so only _turned_on and _notified need checking.
        app._settings = {**app._settings, "notify_done": True}
        app._turned_on = Guarded(app._state_lock, unlocked)
        app._notified = Guarded(app._state_lock, unlocked)
        assert self._run(app, [], [self._done()]) == [("claude:ses", "Done in project")]
        assert "claude:ses" in app._notified
        assert unlocked == []

    def test_clicked_sessions_are_remembered_up_to_a_limit(self, mock_dependencies):
        app = create_app_with_mocks(mock_dependencies)
        app.NOTIFIED_LIMIT = 2
        app._settings = {**app._settings, "notify_done": True}
        sessions = [self._done() for _ in range(3)]
        for index, session in enumerate(sessions):
            session.id = str(index)
        self._run(app, [], sessions)
        assert list(app._notified) == ["claude:1", "claude:2"]


# =============================================================================
# Group 15: Thread Safety & On Refresh (2 → 1 test)
# =============================================================================


class TestThreadSafetyAndRefresh:
    """Tests for thread safety and refresh behavior"""

    def test_state_access_and_refresh(self, mock_dependencies):
        """State access should use lock, and refresh should wake the monitor loop and log."""
        from coding_agent_status_bar.core.models import State

        app = create_app_with_mocks(mock_dependencies)

        # Verify lock exists and works
        assert hasattr(app, "_state_lock")

        with app._state_lock:
            app._state = State(connected=True)
            state = app._state

        assert state.connected  # Direct boolean assertion

        # Test refresh behavior
        app._needs_refresh = False
        app._on_refresh(None)

        mock_dependencies["info"].assert_called()
        assert app._wake.is_set()
        # Drawing again before reading would only show the old state.
        assert not app._needs_refresh

    def test_refresh_reads_again_at_once_and_redraws(self, mock_dependencies):
        """Even when nothing changed, and without waiting for the poll interval."""
        from coding_agent_status_bar.core.models import State

        app = create_app_with_mocks(mock_dependencies)
        app.POLL_INTERVAL = 60
        reads, redrawn = threading.Semaphore(0), threading.Event()

        def read():
            reads.release()
            return State(connected=True)

        with (
            patch("coding_agent_status_bar.app.core.read_bridge_state", side_effect=read),
            patch("PyObjCTools.AppHelper.callLater",
                  side_effect=lambda delay, redraw, *args: redrawn.set()) as call_later,
        ):
            loop = threading.Thread(target=app._run_monitor_loop, daemon=True)
            loop.start()
            assert reads.acquire(timeout=5)
            assert not reads.acquire(timeout=0.2)
            call_later.assert_not_called()
            app._needs_refresh = False

            app._on_refresh(None)
            assert reads.acquire(timeout=5)
            assert redrawn.wait(5)
            assert app._needs_refresh
            assert call_later.call_args.args[1:] == (app._ui_refresh, None)
            # One click reads once, then the loop goes back to waiting.
            assert not reads.acquire(timeout=0.2)

            app._running = False
            app._wake.set()
            loop.join(5)
            assert not loop.is_alive()


# =============================================================================
# Group 16: Additional Coverage (5 → 2 tests)
# =============================================================================


class TestAdditionalCoverage:
    """Additional tests for complete coverage"""

    def test_question_title_and_empty_state(self, mock_dependencies):
        """A pending question wins over working; no sessions means idle."""
        from coding_agent_status_bar.core.models import State, Instance, Agent, SessionStatus

        app = create_app_with_mocks(mock_dependencies)
        agent = Agent(
            id="1", title="test", dir=".", full_dir="/test", status=SessionStatus.BUSY,
            has_pending_ask_user=True, ask_user_title="OpenCode needs your answer",
        )
        app._state = State(instances=[Instance(port=-1, agents=[agent])], connected=True)
        app._update_title()
        assert get_title(app) == "OpenCode: answer"

        app._state = State(instances=[], connected=True)
        app._update_title()
        assert get_title(app) == "Agents idle"

    def test_removed_features_are_gone(self, mock_dependencies):
        app = create_app_with_mocks(mock_dependencies)
        for attr in ("_usage", "_dismissed", "_watch_menu", "_security_alerts", "_add_security_alert", "_focus_terminal"):
            assert not hasattr(app, attr)
