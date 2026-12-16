"""Tests for the list of apps and finding out which are installed (core/apps.py)."""

import sys
from unittest.mock import MagicMock

import pytest

from coding_agent_status_bar.core import apps
from coding_agent_status_bar.core.apps import APPS

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="AppKit requires macOS")


def test_order():
    assert [app.name for app in APPS] == [
        "Claude Code", "Codex", "Antigravity", "Cursor", "OpenCode",
    ]


@pytest.fixture
def found(tmp_path, monkeypatch):
    """Makes macOS find the given app folders, whatever the bundle ID."""
    import AppKit
    import Foundation

    def find(*paths):
        urls = [Foundation.NSURL.fileURLWithPath_(str(path)) for path in paths]
        workspace = MagicMock()
        workspace.URLsForApplicationsWithBundleIdentifier_.return_value = urls
        monkeypatch.setattr(AppKit, "NSWorkspace", MagicMock(
            sharedWorkspace=MagicMock(return_value=workspace)
        ))
        return workspace.URLsForApplicationsWithBundleIdentifier_

    return find


def test_any_location_counts(tmp_path, found):
    app = tmp_path / "Some Folder/Claude.app"
    app.mkdir(parents=True)
    lookup = found(app)
    assert apps.is_installed("com.anthropic.claudefordesktop")
    lookup.assert_called_once_with("com.anthropic.claudefordesktop")


# The second is the Trash of an external drive.
@pytest.mark.parametrize("trash", [".Trash", ".Trashes/501"])
def test_trashed_and_deleted_apps_do_not_count(tmp_path, found, trash):
    trashed = tmp_path / trash / "Claude.app"
    trashed.mkdir(parents=True)
    found()
    assert not apps.is_installed("x")
    found(trashed, tmp_path / "Deleted.app")
    assert not apps.is_installed("x")
    app = tmp_path / "Claude.app"
    app.mkdir()
    found(trashed, app)
    assert apps.is_installed("x")


def test_real_lookup():
    """Finder is on every Mac."""
    assert apps.is_installed("com.apple.finder")
    assert not apps.is_installed("com.example.no-such-app")


def test_installed_apps_are_listed_by_key(monkeypatch):
    monkeypatch.setattr(apps, "is_installed", lambda bundle_id: "openai" in bundle_id)
    assert apps.installed_apps() == {"codex"}


def test_own_app_path_is_only_for_the_built_app(monkeypatch):
    import AppKit

    assert apps.own_app_path() is None  # Python itself
    bundle = MagicMock()
    bundle.objectForInfoDictionaryKey_.return_value = "CodingAgentStatusBar"
    bundle.bundlePath.return_value = "/Apps/Status.app"
    monkeypatch.setattr(AppKit, "NSBundle", MagicMock(mainBundle=MagicMock(return_value=bundle)))
    assert apps.own_app_path() == "/Apps/Status.app"
