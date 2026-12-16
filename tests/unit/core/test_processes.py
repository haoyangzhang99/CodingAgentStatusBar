"""Tests for finding the app a session runs in (core/processes.py)."""

import os
import subprocess
import sys
import time
from unittest.mock import MagicMock

import pytest

from coding_agent_status_bar.core import processes
from coding_agent_status_bar.core.processes import CLOCK_SLACK, Host, Process

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="reads macOS processes")

TERMINAL = Host("Ghostty", "/Applications/Ghostty.app")


@pytest.fixture
def tree(monkeypatch):
    """Sets up process ID -> (parent, when it started) and process ID -> its app."""
    def build(parents, apps):
        table = {pid: Process(parent, started) for pid, (parent, started) in parents.items()}
        monkeypatch.setattr(processes, "process_info", table.get)
        monkeypatch.setattr(processes, "regular_app", apps.get)
    return build


class TestProcessInfo:
    def test_matches_ps(self):
        """Including processes of other users, such as `login` in Terminal."""
        lines = subprocess.run(
            ["/bin/ps", "-axo", "pid=,ppid="], capture_output=True, text=True, check=True,
        ).stdout.splitlines()
        parents = dict(map(int, line.split()) for line in lines)
        read = {pid: processes.process_info(pid) for pid in parents}
        # Processes can end, or lose their parent, in between.
        same = sum(info is not None and info.parent == parents[pid] for pid, info in read.items())
        assert same > 0.9 * len(parents)
        assert read[1] is not None

    def test_start_time(self):
        before = time.time() * 1000
        child = subprocess.Popen(["/bin/sleep", "30"])
        try:
            info = processes.process_info(child.pid)
            assert info is not None and info.parent == os.getpid()
            assert before - 100 <= info.started <= time.time() * 1000 + 100
        finally:
            child.kill()
            child.wait()
        assert processes.process_info(child.pid) is None


class TestReusedIds:
    @pytest.mark.parametrize("started_after,reused", [
        (-60_000, False), (0, False), (CLOCK_SLACK, False), (CLOCK_SLACK + 1, True),
    ])
    def test_a_process_younger_than_the_record_is_another_one(self, tree, started_after, reused):
        tree({10: (1, 1_000_000 + started_after)}, {10: TERMINAL})
        assert processes.is_reused(10, 1_000_000) is reused
        assert processes.host_app(10, 1_000_000) == (None if reused else TERMINAL)

    def test_an_ended_process_is_not_reused(self, tree):
        tree({}, {})
        assert not processes.is_reused(10, 0)


class TestHostApp:
    def test_walks_up_to_the_first_regular_app(self, tree):
        # agent <- shell <- login <- terminal <- launchd
        tree({40: (30, 4), 30: (20, 3), 20: (10, 2), 10: (1, 1), 1: (0, 0)},
             {10: TERMINAL, 1: Host("never", "/never")})
        assert processes.host_app(40, 5) == TERMINAL

    def test_desktop_app_running_the_agent_itself(self, tree):
        tree({10: (1, 1)}, {10: TERMINAL})
        assert processes.host_app(10, 5) == TERMINAL

    def test_none_without_an_app_above(self, tree):
        """As under tmux or ssh, whose servers belong to launchd."""
        tree({30: (20, 3), 20: (1, 2), 1: (0, 0)}, {1: Host("never", "/never")})
        assert processes.host_app(30, 5) is None

    def test_none_when_a_process_has_ended(self, tree):
        tree({}, {10: TERMINAL})
        assert processes.host_app(10, 5) is None
        tree({30: (20, 3)}, {})
        assert processes.host_app(30, 5) is None

    def test_a_loop_ends(self, tree):
        tree({10: (20, 1), 20: (10, 1)}, {})
        assert processes.host_app(10, 5) is None


class TestRegularApp:
    @pytest.fixture
    def running(self, monkeypatch):
        import AppKit

        def set_app(app):
            found = MagicMock(return_value=app)
            monkeypatch.setattr(AppKit, "NSRunningApplication", MagicMock(
                runningApplicationWithProcessIdentifier_=found
            ))
            return found
        return set_app

    @staticmethod
    def _app(policy, url=True):
        app = MagicMock()
        app.activationPolicy.return_value = policy
        app.localizedName.return_value = "Ghostty"
        if url:
            app.bundleURL.return_value.path.return_value = "/Applications/Ghostty.app"
        else:
            app.bundleURL.return_value = None
        return app

    def test_only_apps_with_a_dock_icon_count(self, running):
        import AppKit

        found = running(self._app(AppKit.NSApplicationActivationPolicyRegular))
        assert processes.regular_app(10) == TERMINAL
        found.assert_called_once_with(10)
        for policy in (AppKit.NSApplicationActivationPolicyAccessory,
                       AppKit.NSApplicationActivationPolicyProhibited):
            running(self._app(policy))
            assert processes.regular_app(10) is None
        running(None)
        assert processes.regular_app(10) is None
        running(self._app(AppKit.NSApplicationActivationPolicyRegular, url=False))
        assert processes.regular_app(10) is None
