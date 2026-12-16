"""The Settings window."""

from dataclasses import dataclass
from typing import Any, Callable, Collection, Mapping

from ..core.apps import APPS

# Layout, in points.
WINDOW_WIDTH = 440
MARGIN = 20
PADDING = 12
HEADER_HEIGHT = 22
HEADER_GAP = 6
GROUP_GAP = 18
ROW_HEIGHT = 46
APP_ROW_HEIGHT = 34
NOTE_HEIGHT = 34
TEXT_HEIGHT = 17
SMALL_TEXT_HEIGHT = 15
# The agent list's two columns of switches, each this wide.
COLUMN_WIDTH = 88

TARGET_CLASS = "CodingAgentStatusBarSettingsTarget"


@dataclass(frozen=True)
class Row:
    key: str
    label: str
    help: str


GENERAL = [
    Row("login_item", "Launch at login", "Opens in the background when you log in."),
    Row("auto_launch", "Open when an agent starts",
        "Starting a session in any of the agents below opens it."),
    Row("refresh", "Refresh button", "Checks every agent again right away."),
]
NOTIFICATIONS = [
    Row("notify_attention", "Approvals and questions", "When an agent starts waiting for you."),
    Row("notify_done", "Done", "When an agent finishes working."),
]

INSTALLED_APP_ONLY = "Only in the installed app, not when run from source."
LOGIN_BLOCKED = "Turned off in System Settings > General > Login Items."
NOTIFICATION_NOTE = "Notifications name the app and the project folder, nothing else."
NOTIFICATIONS_DENIED = (
    "macOS is blocking these. Allow Coding Agent Status Bar in System Settings > Notifications."
)
NOTIFICATIONS_UNANSWERED = (
    "macOS hasn’t allowed these yet. Answer its question, or turn a switch off and on to see it again."
)


def target_class() -> Any:
    """An Objective-C class whose instances forward switch clicks to a Python function.
    Objective-C classes can't be defined twice, so a reloaded module reuses the first one."""
    import AppKit
    import objc

    try:
        return objc.lookUpClass(TARGET_CLASS)
    except objc.nosuchclass_error:
        pass

    class CodingAgentStatusBarSettingsTarget(AppKit.NSObject):
        def toggled_(self, sender):
            self.on_toggle(sender)

    return CodingAgentStatusBarSettingsTarget


def label(text: str, font: Any, color: Any) -> Any:
    import AppKit

    field = AppKit.NSTextField.labelWithString_(text)
    field.setFont_(font)
    field.setTextColor_(color)
    return field


class SettingsWindow:
    """A small window with a switch for each setting, in groups like System Settings.

    Closing it only hides it, so reopening it is instant.
    """

    def __init__(self, on_change: Callable[[str, bool], None]):
        import AppKit

        self._on_change = on_change
        self._switches: dict[str, Any] = {}
        self._helps: dict[str, Any] = {}
        self._not_installed: dict[str, Any] = {}
        self._target = target_class().alloc().init()
        self._target.on_toggle = self._toggled
        self._body = AppKit.NSFont.systemFontOfSize_(AppKit.NSFont.systemFontSize())
        self._small = AppKit.NSFont.systemFontOfSize_(AppKit.NSFont.smallSystemFontSize())
        self._bold = AppKit.NSFont.boldSystemFontOfSize_(AppKit.NSFont.systemFontSize())

        groups = [ROW_HEIGHT * len(GENERAL), APP_ROW_HEIGHT * len(APPS),
                  ROW_HEIGHT * len(NOTIFICATIONS)]
        height = (
            2 * MARGIN + sum(groups) + len(groups) * (HEADER_HEIGHT + HEADER_GAP)
            + (len(groups) - 1) * GROUP_GAP + HEADER_GAP + NOTE_HEIGHT
        )
        self.window = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            ((0, 0), (WINDOW_WIDTH, height)),
            AppKit.NSWindowStyleMaskTitled | AppKit.NSWindowStyleMaskClosable,
            AppKit.NSBackingStoreBuffered,
            False,
        )
        self.window.setTitle_("Settings")
        self.window.setReleasedWhenClosed_(False)
        self._content = self.window.contentView()

        y = height - MARGIN
        y = self._add_rows("General", GENERAL, y) - GROUP_GAP
        y = self._add_apps(y) - GROUP_GAP
        y = self._add_rows("Notifications", NOTIFICATIONS, y) - HEADER_GAP
        self._note = AppKit.NSTextField.wrappingLabelWithString_(NOTIFICATION_NOTE)
        self._note.setFont_(self._small)
        self._note.setTextColor_(AppKit.NSColor.secondaryLabelColor())
        self._note.setSelectable_(False)
        self._note.setFrame_((
            (MARGIN + PADDING, y - NOTE_HEIGHT),
            (WINDOW_WIDTH - 2 * (MARGIN + PADDING), NOTE_HEIGHT),
        ))
        self._content.addSubview_(self._note)

    def _add_text(self, text: str, font: Any, color: Any, x: float, y: float, width: float,
                  height: float) -> Any:
        field = label(text, font, color)
        field.setFrame_(((x, y), (width, height)))
        self._content.addSubview_(field)
        return field

    def _add_group(self, title: str, y: float, row_height: float, rows: int) -> float:
        """A header and a rounded box with lines between its rows. Returns the box's top."""
        import AppKit

        y -= HEADER_HEIGHT
        self._add_text(title, self._bold, AppKit.NSColor.labelColor(),
                       MARGIN + PADDING, y, WINDOW_WIDTH / 2, TEXT_HEIGHT)
        y -= HEADER_GAP
        box = AppKit.NSBox.alloc().initWithFrame_(
            ((MARGIN, y - row_height * rows), (WINDOW_WIDTH - 2 * MARGIN, row_height * rows))
        )
        box.setBoxType_(AppKit.NSBoxCustom)
        box.setTitlePosition_(AppKit.NSNoTitle)
        box.setCornerRadius_(10)
        box.setBorderWidth_(0)
        # The same fill as System Settings from macOS 14.
        fill = getattr(AppKit.NSColor, "quaternarySystemFillColor", None)
        box.setFillColor_(fill() if fill else AppKit.NSColor.controlBackgroundColor())
        self._content.addSubview_(box)
        for row in range(1, rows):
            line = AppKit.NSBox.alloc().initWithFrame_((
                (MARGIN + PADDING, y - row_height * row),
                (WINDOW_WIDTH - 2 * (MARGIN + PADDING), 1),
            ))
            line.setBoxType_(AppKit.NSBoxSeparator)
            self._content.addSubview_(line)
        return y

    def _add_switch(self, key: str, name: str, help_text: str, right: float, middle: float,
                    centered: bool = False) -> None:
        """A switch ending at `right`, or centered in a column that does."""
        import AppKit

        switch = AppKit.NSSwitch.alloc().init()
        switch.setControlSize_(AppKit.NSControlSizeSmall)
        width, height = switch.fittingSize()
        x = right - width - ((COLUMN_WIDTH - width) / 2 if centered else 0)
        switch.setFrame_(((x, middle - height / 2), (width, height)))
        switch.setIdentifier_(key)
        switch.setTarget_(self._target)
        switch.setAction_("toggled:")
        switch.setToolTip_(help_text)
        switch.setAccessibilityLabel_(name)
        self._content.addSubview_(switch)
        self._switches[key] = switch

    def _add_rows(self, title: str, rows: list[Row], y: float) -> float:
        """A group of settings, each with a line of help below it."""
        import AppKit

        y = self._add_group(title, y, ROW_HEIGHT, len(rows))
        left, right = MARGIN + PADDING, WINDOW_WIDTH - MARGIN - PADDING
        for row in rows:
            y -= ROW_HEIGHT
            width = right - left - 50
            self._add_text(row.label, self._body, AppKit.NSColor.labelColor(),
                           left, y + 23, width, TEXT_HEIGHT)
            self._helps[row.key] = self._add_text(
                row.help, self._small, AppKit.NSColor.secondaryLabelColor(),
                left, y + 7, width, SMALL_TEXT_HEIGHT,
            )
            self._add_switch(row.key, row.label, row.help, right, y + ROW_HEIGHT / 2)
        return y

    def _add_apps(self, y: float) -> float:
        """The agents, each with a switch for its sessions and one for its Show button."""
        import AppKit

        secondary = AppKit.NSColor.secondaryLabelColor()
        left, right = MARGIN + PADDING, WINDOW_WIDTH - MARGIN - PADDING
        for column, title in enumerate(("Show button", "Sessions")):
            heading = self._add_text(
                title, self._small, secondary,
                right - COLUMN_WIDTH * (column + 1), y - HEADER_HEIGHT, COLUMN_WIDTH,
                SMALL_TEXT_HEIGHT,
            )
            heading.setAlignment_(AppKit.NSTextAlignmentCenter)
        y = self._add_group("Agents", y, APP_ROW_HEIGHT, len(APPS))
        for app in APPS:
            y -= APP_ROW_HEIGHT
            middle = y + APP_ROW_HEIGHT / 2
            name = self._add_text(app.name, self._body, AppKit.NSColor.labelColor(),
                                  left, middle - TEXT_HEIGHT / 2 + 1, 100, TEXT_HEIGHT)
            name.sizeToFit()
            self._not_installed[app.key] = self._add_text(
                "App not installed", self._small, secondary,
                left + name.frame().size.width + 6, middle - SMALL_TEXT_HEIGHT / 2 + 0.5,
                110, SMALL_TEXT_HEIGHT,
            )
            self._add_switch(
                app.key, f"{app.name} sessions",
                f"{app.name} sessions in the menu bar, the dropdown and notifications.",
                right - COLUMN_WIDTH, middle, centered=True,
            )
            self._add_switch(
                f"show_{app.key}", f"Show {app.short} button",
                f"A button in the dropdown that brings the {app.short} app to the front.",
                right, middle, centered=True,
            )
        return y

    def update(
        self,
        values: Mapping[str, bool],
        installed: Collection[str],
        login_available: bool = True,
        login_blocked: bool = False,
        notifications_available: bool = True,
        notifications_denied: bool = False,
        notifications_unanswered: bool = False,
    ) -> None:
        """Show the current settings, and why one can't work if that's so."""
        import AppKit

        for key, switch in self._switches.items():
            state = (
                AppKit.NSControlStateValueOn if values[key] else AppKit.NSControlStateValueOff
            )
            # Setting it again would cut the switch's animation short.
            if switch.state() != state:
                switch.setState_(state)
        for key, field in self._not_installed.items():
            field.setHidden_(key in installed)

        self._switches["login_item"].setEnabled_(login_available)
        self._helps["login_item"].setStringValue_(
            INSTALLED_APP_ONLY if not login_available
            else LOGIN_BLOCKED if login_blocked
            else GENERAL[0].help
        )
        for row in NOTIFICATIONS:
            self._switches[row.key].setEnabled_(notifications_available)
        self._note.setStringValue_(
            INSTALLED_APP_ONLY if not notifications_available
            else NOTIFICATIONS_DENIED if notifications_denied
            else NOTIFICATIONS_UNANSWERED if notifications_unanswered
            else NOTIFICATION_NOTE
        )

    def is_visible(self) -> bool:
        return bool(self.window.isVisible())

    def show(self) -> None:
        import AppKit

        if not self.window.isVisible():
            self.window.center()
        # A menu bar app isn't active, so its window would open behind other apps' windows.
        AppKit.NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        self.window.makeKeyAndOrderFront_(None)

    def _toggled(self, sender: Any) -> None:
        import AppKit

        self._on_change(str(sender.identifier()), sender.state() == AppKit.NSControlStateValueOn)
