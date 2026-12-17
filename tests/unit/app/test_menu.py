"""Tests for the dropdown's session rows (ui/menu.py)."""

import sys
from unittest.mock import MagicMock

import pytest

from tests.conftest import MockMenuItem

# Mock rumps before importing the menu module
if "rumps" not in sys.modules:
    mock_rumps = MagicMock()
    mock_rumps.MenuItem = MockMenuItem
    sys.modules["rumps"] = mock_rumps
else:
    sys.modules["rumps"].MenuItem = MockMenuItem

import coding_agent_status_bar.ui.menu as menu_module  # noqa: E402
from coding_agent_status_bar.ui.menu import (  # noqa: E402
    MenuBuilder,
    truncate_with_tooltip,
)
from coding_agent_status_bar.core.models import (  # noqa: E402
    Agent,
    HookState,
    Instance,
    SessionStatus,
    State,
    Tool,
)

EMOJI = "🤖🔔🔒🔧❓🔄⏳💤└●○🔴🟠🟡🟢📅🌐⚠️"


def make_agent(aid="agent-1", title="Test Agent", status=SessionStatus.BUSY, **kwargs):
    return Agent(id=aid, title=title, dir="project", full_dir="/home/user/project",
                 status=status, **kwargs)


def connected(*instances):
    return State(connected=True, instances=list(instances))


@pytest.fixture
def builder():
    return MenuBuilder(port_names_cache={})


@pytest.fixture
def on_select():
    """Gives each row its own callback, named for its session."""
    return lambda session: f"show {session.pid if session is not None else None}"


class TestTruncateWithTooltip:
    @pytest.mark.parametrize("text,max_length,prefix,expected,truncated", [
        ("Short", 20, "", "Short", False),
        ("A" * 20, 20, "", "A" * 20, False),
        ("This is a very long text that exceeds the limit", 20, "", "This is a very long…", True),
        ("Hello", 20, ">>> ", ">>> Hello", False),
    ])
    def test_truncation(self, text, max_length, prefix, expected, truncated):
        item = truncate_with_tooltip(text, max_length=max_length, prefix=prefix)
        assert item.title == expected
        if truncated:
            item._menuitem.setToolTip_.assert_called_once_with(text)
        else:
            item._menuitem.setToolTip_.assert_not_called()

    def test_callback_preserved(self):
        cb = MagicMock()
        assert truncate_with_tooltip("Test", 20, callback=cb).callback is cb


class TestBuildDynamicItems:
    @pytest.mark.parametrize("state", [None, State(connected=False)])
    def test_not_connected(self, builder, state):
        items = builder.build_dynamic_items(state)
        assert [i.title for i in items] == ["OpenCode", "No OpenCode instances"]

    def test_sessions_across_processes_and_click_shows_opencode(self, builder, on_select):
        state = connected(
            Instance(port=-1, agents=[make_agent()]),
            Instance(port=-2, agents=[make_agent("agent-2", "Second", SessionStatus.IDLE)]),
        )
        items = builder.build_dynamic_items(state, on_select=on_select)
        assert [i.title for i in items] == ["OpenCode", "Test Agent", "Second"]
        # The header is a label, matching the Codex and Claude Code sections.
        assert items[0].callback is None
        assert [i.callback for i in items[1:]] == ["show 0", "show 0"]

    def test_subagents_nest_under_parent_and_are_not_clickable(self, builder, on_select):
        parent = make_agent("root", "Root")
        child = make_agent("child", "Child", parent_id="root")
        idle_child = make_agent("child2", "Child 2", SessionStatus.IDLE, parent_id="root")
        items = builder.build_dynamic_items(
            connected(Instance(port=-1, agents=[child, parent, idle_child])),
            on_select=on_select,
        )[1:]
        assert [i.title for i in items] == ["Root", "Child", "Child 2"]
        assert [i.symbol_name for i in items] == ["terminal", "circle.fill", "circle"]
        assert items[1].callback is None
        items[1]._menuitem.setIndentationLevel_.assert_called_with(1)
        assert not any(ch in i.title for i in items for ch in EMOJI)

    def test_subagents_without_a_listed_parent_get_their_own_rows(self, builder, on_select):
        """The parent can leave the list, or sit in between, while a sub-agent still works."""
        waiting = make_agent("child", "Child", parent_id="gone",
                             tools=[Tool(name="Approval required", permission_pending=True)])
        nested = make_agent("nested", "Nested", parent_id="child")
        items = builder.build_dynamic_items(
            connected(Instance(port=-1, agents=[waiting, nested])), on_select=on_select,
        )[1:]
        assert [i.title for i in items] == ["Child", "Approval required", "Nested"]
        assert [items[0].symbol_name, items[2].symbol_name] == ["hand.raised", "terminal"]
        assert items[0].callback and items[2].callback
        items[0]._menuitem.setIndentationLevel_.assert_not_called()

    def test_orphan_subagents_come_after_listed_sessions(self, builder):
        items = builder.build_dynamic_items(connected(Instance(port=-1, agents=[
            make_agent("orphan", "Orphan", parent_id="gone"),
            make_agent("root", "Root"), make_agent("child", "Child", parent_id="root"),
        ])))
        assert [i.title for i in items] == ["OpenCode", "Root", "Child", "Orphan"]

    def test_idle_process_name_is_never_blank(self, builder):
        builder.build_dynamic_items(connected(Instance(port=-1, agents=[make_agent(title="(@x)")])))
        items = builder.build_dynamic_items(connected(Instance(port=-1, agents=[])))
        assert items[1].title == "project (idle)"

    def test_idle_process_uses_last_title_or_fallback(self, builder, on_select):
        state = connected(Instance(port=-1, agents=[]))
        items = builder.build_dynamic_items(state, on_select=on_select)
        assert items[1].title == "OpenCode idle"
        assert items[1].symbol_name == "moon.zzz"
        assert items[1]._menuitem.setImage_.call_args.args[0].isTemplate()
        # macOS 27 hides menu icons unless the item asks to show them.
        items[1]._menuitem.setPreferredImageVisibility_.assert_called_once_with(1)
        assert items[1].callback == "show 1"

        # After a session was seen, the idle row reuses its title.
        builder.build_dynamic_items(connected(Instance(port=-1, agents=[make_agent()])))
        assert builder.build_dynamic_items(state)[1].title == "Test Agent (idle)"

    def test_name_cache_drops_stopped_processes_and_rotates(self, on_select):
        builder = MenuBuilder(port_names_cache={-9: "Gone"}, port_names_limit=1)
        state = connected(*[
            Instance(port=-i, agents=[make_agent(f"a{i}", f"Agent {i}")]) for i in (1, 2, 3)
        ])
        builder.build_dynamic_items(state, on_select=on_select)
        assert -9 not in builder._port_names
        assert -3 in builder._port_names and len(builder._port_names) <= 2


def test_real_menu_item_keeps_its_icon_visible():
    """On macOS 27 a real menu item is told to show its icon; older macOS has no such setting."""
    import AppKit
    from types import SimpleNamespace

    item = SimpleNamespace(_menuitem=AppKit.NSMenuItem.alloc().init())
    menu_module.set_menu_symbol(item, "terminal")
    assert item._menuitem.image() is not None
    if hasattr(item._menuitem, "preferredImageVisibility"):
        assert item._menuitem.preferredImageVisibility() == menu_module.IMAGE_VISIBLE


def test_headers_are_native_section_headers():
    """A real menu item, so this runs apart from the stand-in for rumps."""
    import os
    import subprocess

    script = (
        "from coding_agent_status_bar.ui.menu import section_header\n"
        "import AppKit, rumps\n"
        "item = section_header('Codex')\n"
        "assert item.title == 'Codex'\n"
        "native = AppKit.NSMenuItem.respondsToSelector_('sectionHeaderWithTitle:')\n"
        "assert bool(native) == bool(native and item._menuitem.isSectionHeader())\n"
        "app = rumps.App('test')\n"
        "app.menu.add(item)\n"
        "assert not item._menuitem.isEnabled() or native\n"
    )
    src = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "src"))
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                            env={**os.environ, "PYTHONPATH": src}, timeout=60)
    assert result.returncode == 0, result.stderr


def test_rebuilding_the_menu_lets_go_of_the_old_rows():
    """rumps keeps every item it makes, with its callback and image, in a table that it never
    cleans up. Each rebuild must remove the rows it replaces, so memory doesn't grow while the app
    runs. A real menu, so this runs apart from the stand-in for rumps."""
    import os
    import subprocess

    script = (
        "from rumps.rumps import NSApp\n"
        "from coding_agent_status_bar.app.core import StatusBarApp\n"
        "from coding_agent_status_bar.core.models import (\n"
        "    Agent, HookState, Instance, SessionStatus, State, Tool)\n"
        "StatusBarApp._run_monitor_loop = lambda self: None\n"
        "app = StatusBarApp()\n"
        "app._settings = {key: True for key in app._settings}\n"
        "def agent(name, **kwargs):\n"
        "    return Agent(id=name, title='T' * 60, dir='p', full_dir='/p',\n"
        "                 status=SessionStatus.BUSY, host='Terminal', **kwargs)\n"
        "approval = [Tool(name='Approval required', permission_pending=True)]\n"
        "app._claude = HookState(running=True, sessions=[\n"
        "    agent('a', tools=approval), agent('b', has_pending_ask_user=True, ask_user_title='Q')])\n"
        "app._codex = HookState(running=True)\n"
        "app._state = State(connected=True, instances=[\n"
        "    Instance(port=1, agents=[agent('c'), agent('d', parent_id='c')]), Instance(port=2)])\n"
        "table = NSApp._ns_to_py_and_callback\n"
        "app._build_menu()\n"
        "before = len(table)\n"
        "rows = len(app._session_items)\n"
        "assert rows >= 10, rows\n"
        "for _ in range(50):\n"
        "    app._build_menu()\n"
        "assert len(table) == before, (before, len(table))\n"
        "assert len(app._session_items) == rows\n"
        "# The rows that are showing can still be clicked.\n"
        "clickable = [i for i in app._session_items if i._menuitem.action() is not None]\n"
        "assert clickable and all(table[i._menuitem][0] is i for i in clickable)\n"
        "# Static items, such as Quit, stay.\n"
        "assert table[app._quit_item._menuitem][0] is app._quit_item\n"
    )
    src = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "src"))
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                            env={**os.environ, "PYTHONPATH": src}, timeout=60)
    assert result.returncode == 0, result.stderr


class TestRowClicks:
    def test_row_without_an_app_to_show_is_not_clickable(self, builder):
        state = HookState(running=True, sessions=[make_agent()])
        items = builder.build_hook_items(state, "Codex", on_select=lambda session: None)
        assert [i.callback for i in items] == [None, None]

    def test_tooltip_names_the_app_that_comes_forward(self, builder, on_select):
        [item] = builder.build_agent_items(make_agent(host="Ghostty"), 0, on_select)
        item._menuitem.setToolTip_.assert_called_once_with("Brings Ghostty to the front")

    def test_tooltip_keeps_a_long_title(self, builder, on_select):
        title = "A" * 60
        [item] = builder.build_agent_items(make_agent(title=title, host="Ghostty"), 0, on_select)
        item._menuitem.setToolTip_.assert_called_with(f"{title}\n\nBrings Ghostty to the front")


class TestBuildHookItems:
    @pytest.mark.parametrize("state", [None, HookState(running=False, sessions=[make_agent()])])
    def test_hidden_while_app_is_not_running(self, builder, state):
        assert builder.build_hook_items(state, "Codex") == []

    @pytest.mark.parametrize("name", ["Codex", "Claude Code"])
    def test_idle_app(self, builder, on_select, name):
        items = builder.build_hook_items(HookState(running=True), name, on_select=on_select)
        assert [i.title for i in items] == [name, f"{name} idle"]
        assert items[0].callback is None
        assert items[1].symbol_name == "moon.zzz" and items[1].callback == "show None"

    def test_sessions_use_opencode_row_style(self, builder, on_select):
        approval = make_agent("a", "api", tools=[Tool(name="Approval required", permission_pending=True)])
        done = make_agent("b", "web", SessionStatus.IDLE)
        items = builder.build_hook_items(
            HookState(running=True, sessions=[approval, done]), "Codex", on_select=on_select
        )
        assert [i.title for i in items] == ["Codex", "api", "Approval required", "web"]
        assert [items[1].symbol_name, items[3].symbol_name] == ["hand.raised", "checkmark.circle"]
        items[2]._menuitem.setToolTip_.assert_called_with("Codex is waiting for you to approve a request")
        assert items[1].callback == "show 0" and items[2].callback is None
        assert not any(ch in i.title for i in items for ch in EMOJI)

    def test_claude_question_row(self, builder):
        asks = make_agent("a", "api", has_pending_ask_user=True,
                          ask_user_title="Claude Code needs your answer")
        items = builder.build_hook_items(HookState(running=True, sessions=[asks]), "Claude Code")
        assert [i.title for i in items] == ["Claude Code", "api", "Claude Code needs your answer"]
        assert items[1].symbol_name == "questionmark.circle"


class TestMenuSymbols:
    def test_icon_asks_to_be_shown(self):
        """macOS 27 hides menu item images unless the item asks for them."""
        item = MockMenuItem("Row")
        item._menuitem.respondsToSelector_.return_value = True
        menu_module.set_menu_symbol(item, "terminal")
        item._menuitem.respondsToSelector_.assert_called_with("setPreferredImageVisibility:")
        item._menuitem.setPreferredImageVisibility_.assert_called_once_with(1)
        assert item._menuitem.setImage_.call_args.args[0].isTemplate()

    def test_older_macos_still_gets_the_icon(self):
        item = MockMenuItem("Row")
        item._menuitem.respondsToSelector_.return_value = False
        menu_module.set_menu_symbol(item, "terminal")
        item._menuitem.setPreferredImageVisibility_.assert_not_called()
        assert item._menuitem.setImage_.call_args.args[0].isTemplate()


def color_of(image):
    """The most colorful pixel's saturation."""
    import AppKit

    bitmap = AppKit.NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
    colors = [
        bitmap.colorAtX_y_(x, y).colorUsingColorSpaceName_(AppKit.NSCalibratedRGBColorSpace)
        for x in range(bitmap.pixelsWide()) for y in range(bitmap.pixelsHigh())
    ]
    return max(color.saturationComponent() for color in colors if color.alphaComponent() > 0.5)


class TestBuildAgentItems:
    @pytest.mark.parametrize("kwargs,yellow", [
        ({}, False),
        ({"status": SessionStatus.IDLE}, False),
        ({"tools": [Tool(name="Approval required", permission_pending=True)]}, True),
        ({"has_pending_ask_user": True}, True),
    ])
    def test_only_a_session_that_needs_you_is_yellow(self, builder, kwargs, yellow):
        item = builder.build_agent_items(make_agent(**kwargs), 0)[0]
        image = item._menuitem.setImage_.call_args.args[0]
        assert bool(image.isTemplate()) is not yellow
        assert (color_of(image) > 0.5) is yellow

    @pytest.mark.parametrize("kwargs,symbol", [
        ({}, "terminal"),
        ({"status": SessionStatus.IDLE}, "checkmark.circle"),
        ({"tools": [Tool(name="Approval required", permission_pending=True)]}, "hand.raised"),
        ({"has_pending_ask_user": True}, "questionmark.circle"),
        ({"has_pending_ask_user": True,
          "tools": [Tool(name="Approval required", permission_pending=True)]}, "questionmark.circle"),
    ])
    def test_session_symbol_matches_menu_bar(self, builder, kwargs, symbol):
        items = builder.build_agent_items(make_agent(**kwargs), 0)
        assert items[0].symbol_name == symbol
        assert items[0].title == "Test Agent"

    def test_branch_suffix_removed_from_title(self, builder):
        items = builder.build_agent_items(make_agent(title="Project (@feature/x)"), 0)
        assert items[0].title == "Project"

    def test_approval_row(self, builder):
        agent = make_agent(tools=[Tool(name="Approval required", permission_pending=True)])
        items = builder.build_agent_items(agent, 0)
        assert [i.title for i in items] == ["Test Agent", "Approval required"]
        # Only the session's own row has an icon.
        items[1]._menuitem.setImage_.assert_not_called()
        items[1]._menuitem.setIndentationLevel_.assert_called_with(2)

    def test_tools_without_a_pending_approval_are_not_listed(self, builder):
        agent = make_agent(tools=[Tool(name="bash")])
        assert len(builder.build_agent_items(agent, 0)) == 1

    def test_question_row(self, builder):
        agent = make_agent(status=SessionStatus.IDLE, has_pending_ask_user=True,
                           ask_user_title="OpenCode needs your answer")
        items = builder.build_agent_items(agent, 0)
        assert [i.title for i in items] == ["Test Agent", "OpenCode needs your answer"]
        items[1]._menuitem.setImage_.assert_not_called()

    def test_question_without_title_adds_no_row(self, builder):
        agent = make_agent(has_pending_ask_user=True, ask_user_title="")
        assert len(builder.build_agent_items(agent, 0)) == 1

    @pytest.mark.parametrize("title", ["", "  ", "(@feature/x)", " (@explore subagent)"])
    def test_blank_title_falls_back_to_the_folder(self, builder, title):
        agent = make_agent(title=title)
        assert builder.build_agent_items(agent, 0)[0].title == "project"
        agent.dir = ""
        assert builder.build_agent_items(agent, 0)[0].title == "Untitled"
