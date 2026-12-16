"""Launch at login, through a launch agent in ~/Library/LaunchAgents."""

import os
import plistlib
import subprocess
from pathlib import Path

from .apps import BUNDLE_ID

ON, OFF = "on", "off"
# The file is there, but you turned it off in System Settings.
BLOCKED = "blocked"
# SMAppServiceStatusRequiresApproval
REQUIRES_APPROVAL = 2


def launch_agent() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{BUNDLE_ID}.plist"


def contents(app_path: str) -> dict:
    return {
        "Label": BUNDLE_ID,
        # `open` leaves an app that's already running as it is, so an agent that opens it at the
        # same moment never makes a second copy.
        "ProgramArguments": ["/usr/bin/open", "-g", app_path],
        "RunAtLoad": True,
        "LimitLoadToSessionType": "Aqua",
        "AssociatedBundleIdentifiers": [BUNDLE_ID],
    }


def system_status(path: Path) -> int:
    """What System Settings > General > Login Items says about this launch agent."""
    import Foundation
    import objc

    found: dict = {}
    objc.loadBundle(
        "ServiceManagement", found,
        bundle_path="/System/Library/Frameworks/ServiceManagement.framework",
    )
    service = found.get("SMAppService")
    # It's new in macOS 13, as is the switch in System Settings.
    if service is None:
        return 0
    return service.statusForLegacyURL_(Foundation.NSURL.fileURLWithPath_(str(path)))


def is_disabled() -> bool:
    """Whether `launchctl disable` turned this launch agent off."""
    try:
        result = subprocess.run(
            ["/bin/launchctl", "print-disabled", f"gui/{os.getuid()}"],
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    # Before macOS 13 it says "true" rather than "disabled".
    return any(
        line.split("=>")[-1].strip() in ("disabled", "true")
        for line in result.stdout.splitlines() if f'"{BUNDLE_ID}"' in line
    )


def login_state(app_path: str) -> str:
    """Whether macOS will open this app at the next login."""
    path = launch_agent()
    try:
        with path.open("rb") as file:
            agent = plistlib.load(file)
    except (OSError, ValueError, plistlib.InvalidFileException):
        return OFF
    if (
        not isinstance(agent, dict)
        or agent.get("RunAtLoad") is not True
        or agent.get("Disabled") is True
        # One left by a copy of the app somewhere else doesn't open this one.
        or agent.get("ProgramArguments") != contents(app_path)["ProgramArguments"]
    ):
        return OFF
    return BLOCKED if system_status(path) == REQUIRES_APPROVAL or is_disabled() else ON


def set_login_item(enabled: bool, app_path: str) -> None:
    """Add or remove the launch agent. It isn't loaded now, since the app is already open."""
    path = launch_agent()
    if not enabled:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_bytes(plistlib.dumps(contents(app_path)))
        # launchd ignores a file that others can change.
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    if is_disabled():
        subprocess.run(
            ["/bin/launchctl", "enable", f"gui/{os.getuid()}/{BUNDLE_ID}"],
            check=True, capture_output=True, timeout=5,
        )
