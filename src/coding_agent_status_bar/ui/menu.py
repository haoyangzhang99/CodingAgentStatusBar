"""
Menu Builder - Constructs rumps menu items for Coding Agent Status Bar
"""

from typing import Any, Callable, Iterable, Optional, Union

import rumps

from ..core.models import Agent, HookState, Instance, SessionStatus, State

# Gives the rumps callback for clicking a row, or None if there's no app to bring forward. It gets
# the row's session, or the idle OpenCode process or None for a row without a session.
OnSelect = Callable[[Union[Agent, Instance, None]], Optional[Callable]]

# NSMenuItemImageVisibilityVisible (macOS 27), for PyObjC versions that don't define it.
IMAGE_VISIBLE = 1

# Truncation limits for menu items
TITLE_MAX_LENGTH = 40
TOOL_ARG_MAX_LENGTH = 30

# Lines a row without an icon up with the title of the session above it.
DETAIL_INDENT = 2


def tint_yellow(image: Any, size: tuple) -> Any:
    """A yellow copy of a template image, for things that need you. Only the image's pixels
    are colored, so text next to it keeps its native color."""
    import AppKit

    colored = AppKit.NSImage.alloc().initWithSize_(size)
    colored.lockFocus()
    try:
        rect = ((0, 0), size)
        image.drawInRect_fromRect_operation_fraction_(
            rect, AppKit.NSZeroRect, AppKit.NSCompositingOperationSourceOver, 1.0
        )
        AppKit.NSColor.systemYellowColor().set()
        AppKit.NSRectFillUsingOperation(rect, AppKit.NSCompositingOperationSourceIn)
    finally:
        colored.unlockFocus()
    colored.setTemplate_(False)
    return colored


def forget(items: Iterable[Any]) -> None:
    """Let go of menu items that left the menu. rumps keeps every item it makes, with its
    callback and image, in a table for clicks, and never removes one."""
    table = getattr(getattr(rumps, "rumps", None), "NSApp", None)
    table = getattr(table, "_ns_to_py_and_callback", None)
    if not isinstance(table, dict):
        return
    for item in items:
        native = getattr(item, "_menuitem", None)
        if native is not None:
            table.pop(native, None)


def section_header(title: str) -> rumps.MenuItem:
    """A label above a group of rows, in the style macOS uses for that."""
    # Without a callback, rumps shows it as a disabled item, which is the style before macOS 14.
    item = rumps.MenuItem(title)
    try:
        import AppKit

        if AppKit.NSMenuItem.respondsToSelector_("sectionHeaderWithTitle:"):
            # The header can't be clicked, so the item rumps made, and its entry, aren't needed.
            forget([item])
            item._menuitem = AppKit.NSMenuItem.sectionHeaderWithTitle_(title)
    except Exception:
        pass
    return item


def set_menu_symbol(item: Any, symbol: str, attention: bool = False) -> None:
    """Give a menu item a monochrome SF Symbol that adapts to light/dark menus, or a yellow one
    if it needs you."""
    item.symbol_name = symbol
    try:
        import AppKit

        image = AppKit.NSImage.imageWithSystemSymbolName_accessibilityDescription_(
            symbol, None
        )
        if image is None:
            return
        image.setTemplate_(True)
        item._menuitem.setImage_(tint_yellow(image, image.size()) if attention else image)
        # From macOS 27, AppKit hides menu item images in apps built with its SDK, as
        # install.sh builds this one, unless an item asks for its image to be shown.
        if item._menuitem.respondsToSelector_("setPreferredImageVisibility:"):
            item._menuitem.setPreferredImageVisibility_(
                getattr(AppKit, "NSMenuItemImageVisibilityVisible", IMAGE_VISIBLE)
            )
    except Exception:
        # A missing icon must never break the menu; the text still shows.
        pass


def set_menu_indent(item: Any, level: int) -> None:
    """Indent natively; leading spaces would sit between the icon and the text."""
    if level <= 0:
        return
    try:
        item._menuitem.setIndentationLevel_(level)
    except Exception:
        pass


def truncate_with_tooltip(
    text: str, max_length: int, prefix: str = "", callback: Optional[Callable] = None
) -> rumps.MenuItem:
    """Create a menu item, adding a tooltip with the full text if truncated."""
    is_truncated = len(text) > max_length
    display_text = text[: max_length - 1] + "…" if is_truncated else text

    item = rumps.MenuItem(f"{prefix}{display_text}", callback=callback)
    if is_truncated:
        item._menuitem.setToolTip_(text)
    return item


def display_title(agent: Agent) -> str:
    """A session's title without branch info, such as "Title (@feature/branch)", or its folder
    if that leaves nothing."""
    return agent.title.split("(@")[0].strip() or agent.dir or "Untitled"


class MenuBuilder:
    """Builds the dropdown's session rows."""

    def __init__(self, port_names_cache: dict, port_names_limit: int = 50):
        """
        Args:
            port_names_cache: Instance key -> last known session title, used to
                label an OpenCode process whose sessions have all gone quiet
            port_names_limit: Max cached names before cleanup
        """
        self._port_names = port_names_cache
        self._port_names_limit = port_names_limit

    def build_dynamic_items(
        self, state: Optional[State], on_select: Optional[OnSelect] = None
    ) -> list:
        """Build the OpenCode section: a header, then every OpenCode process and its
        recent sessions.

        Args:
            state: Current application state
            on_select: Gives the callback for clicking a row
        """
        items: list = [section_header("OpenCode")]

        if state is None or not state.connected:
            items.append(rumps.MenuItem("No OpenCode instances"))
            return items

        # Keep cached names only for processes that are still running
        active_ports = {inst.port for inst in state.instances}
        self._port_names = {
            p: n for p, n in self._port_names.items() if p in active_ports
        }

        for instance in state.instances:
            main_agents = [a for a in instance.agents if not a.is_subagent]
            main_ids = {a.id for a in main_agents}
            sub_agents_map: dict[str, list[Agent]] = {}
            # A sub-agent can outlive its parent's row, or belong to another sub-agent.
            orphans: list[Agent] = []
            for a in instance.agents:
                if a.parent_id is None:
                    continue
                if a.parent_id in main_ids:
                    sub_agents_map.setdefault(a.parent_id, []).append(a)
                else:
                    orphans.append(a)

            if main_agents:
                self._port_names[instance.port] = display_title(main_agents[0])
                if len(self._port_names) > self._port_names_limit:
                    keys = list(self._port_names.keys())
                    for k in keys[: len(keys) // 2]:
                        del self._port_names[k]

                for agent in main_agents:
                    items.extend(self.build_agent_items(agent, 0, on_select))
                    for sub_agent in sub_agents_map.get(agent.id, []):
                        items.extend(self.build_agent_items(sub_agent, 1, on_select))

            for agent in orphans:
                items.extend(self.build_agent_items(agent, 0, on_select))

            if not main_agents and not orphans:
                cached_name = self._port_names.get(instance.port)
                idle_title = f"{cached_name} (idle)" if cached_name else "OpenCode idle"
                idle_item = rumps.MenuItem(
                    idle_title, callback=on_select(instance) if on_select else None
                )
                set_menu_symbol(idle_item, "moon.zzz")
                items.append(idle_item)

        return items

    def build_hook_items(
        self,
        state: Optional[HookState],
        app_name: str,
        on_select: Optional[OnSelect] = None,
    ) -> list:
        """Build the section for an app reported by hooks: a header and its recent
        sessions, or nothing while the app isn't running.

        Args:
            state: Current state of the app
            app_name: Header and label text, such as "Codex"
            on_select: Gives the callback for clicking a row
        """
        if state is None or not state.running:
            return []
        items: list = [section_header(app_name)]
        if not state.sessions:
            idle_item = rumps.MenuItem(
                f"{app_name} idle", callback=on_select(None) if on_select else None
            )
            set_menu_symbol(idle_item, "moon.zzz")
            items.append(idle_item)
        for session in state.sessions:
            items.extend(self.build_agent_items(session, 0, on_select, app_name=app_name))
        return items

    def build_agent_items(
        self,
        agent: Agent,
        indent: int,
        on_select: Optional[OnSelect] = None,
        app_name: str = "OpenCode",
    ) -> list:
        """Build the row for one session, plus rows for what it's waiting on.

        Symbols match the menu bar: terminal = working, checkmark = done,
        question mark = waiting for an answer, hand = waiting for approval. The rows below it have
        none, so only the session's own icon says how it's doing.
        """
        items = []
        approval = agent.needs_approval

        if indent > 0:
            # Sub-agents: filled circle while working; rows are not clickable
            symbol = "circle.fill" if agent.status == SessionStatus.BUSY else "circle"
            callback = None
        else:
            if agent.has_pending_ask_user:
                symbol = "questionmark.circle"
            elif approval:
                symbol = "hand.raised"
            elif agent.status == SessionStatus.BUSY:
                symbol = "terminal"
            else:
                symbol = "checkmark.circle"
            callback = on_select(agent) if on_select else None

        title = display_title(agent)
        agent_item = truncate_with_tooltip(title, TITLE_MAX_LENGTH, callback=callback)
        if callback is not None and agent.host:
            brings = f"Brings {agent.host} to the front"
            agent_item._menuitem.setToolTip_(
                f"{title}\n\n{brings}" if len(title) > TITLE_MAX_LENGTH else brings
            )
        set_menu_symbol(
            agent_item, symbol, attention=approval or agent.has_pending_ask_user
        )
        set_menu_indent(agent_item, indent)
        items.append(agent_item)

        for tool in agent.tools:
            if not tool.may_need_permission:
                continue
            item = truncate_with_tooltip(tool.name, TOOL_ARG_MAX_LENGTH)
            set_menu_indent(item, indent + DETAIL_INDENT)
            item._menuitem.setToolTip_(f"{app_name} is waiting for you to approve a request")
            items.append(item)

        if agent.has_pending_ask_user and agent.ask_user_title:
            item = truncate_with_tooltip(agent.ask_user_title, TITLE_MAX_LENGTH)
            set_menu_indent(item, indent + DETAIL_INDENT)
            item._menuitem.setToolTip_(
                f"Awaiting user response\n\n{agent.ask_user_title}"
            )
            items.append(item)

        return items
