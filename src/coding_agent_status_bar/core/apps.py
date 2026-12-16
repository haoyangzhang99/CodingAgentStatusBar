"""The apps shown in the menu bar, in the order they're listed, and what's installed."""

from dataclasses import dataclass
from typing import Optional

BUNDLE_ID = "io.github.haoyangzhang99.CodingAgentStatusBar"
# The launcher's file name in the app that install.sh builds.
EXECUTABLE = "CodingAgentStatusBar"


@dataclass(frozen=True)
class App:
    key: str  # Its name in settings, and its folder of status files
    name: str
    short: str  # For the menu bar and the Show button
    bundle_id: str  # Its desktop app


APPS: list[App] = [
    App("claude", "Claude Code", "Claude", "com.anthropic.claudefordesktop"),
    App("codex", "Codex", "Codex", "com.openai.codex"),
    App("antigravity", "Antigravity", "Antigravity", "com.google.antigravity"),
    App("cursor", "Cursor", "Cursor", "com.todesktop.230313mzl4w4u92"),
    App("opencode", "OpenCode", "OpenCode", "ai.opencode.desktop"),
]
APPS_BY_KEY: dict[str, App] = {app.key: app for app in APPS}


def is_installed(bundle_id: str) -> bool:
    """Whether macOS knows a desktop app with this bundle ID, wherever it is. One in the Trash
    doesn't count."""
    import AppKit

    urls = AppKit.NSWorkspace.sharedWorkspace().URLsForApplicationsWithBundleIdentifier_(bundle_id)
    return any(
        url.checkResourceIsReachableAndReturnError_(None)[0]
        # An external drive's is called .Trashes.
        and not {".Trash", ".Trashes"} & set(url.pathComponents())
        for url in urls or []
    )


def installed_apps() -> frozenset[str]:
    """Keys of the apps whose desktop app is installed. Call it on the main thread."""
    return frozenset(app.key for app in APPS if is_installed(app.bundle_id))


def own_app_path() -> Optional[str]:
    """Where this app is, or None when it runs from source rather than as the built app."""
    import AppKit

    bundle = AppKit.NSBundle.mainBundle()
    if bundle.objectForInfoDictionaryKey_("CFBundleExecutable") != EXECUTABLE:
        return None
    return str(bundle.bundlePath())
