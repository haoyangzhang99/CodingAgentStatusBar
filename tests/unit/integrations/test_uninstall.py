"""Tests for uninstall.sh, run against a temporary home folder."""

import json
import os
import subprocess
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
PLUGIN = "// Installed by Coding Agent Status Bar. Re-run install.sh if you move the project folder.\n"
STATUS = ["bridge", "codex", "claude", "cursor", "antigravity"]


def uninstall(home, **env):
    result = subprocess.run(
        ["/bin/bash", str(REPO / "uninstall.sh")], capture_output=True, text=True, timeout=60,
        env={**os.environ, "HOME": str(home), **env},
    )
    assert result.returncode == 0, result.stderr
    return result


def fill(config_home):
    """What an older version leaves in a config folder."""
    folder = config_home / "coding-agent-status-bar"
    for name in STATUS:
        (folder / name).mkdir(parents=True)
    for name in ("claude-usage.json", "dismissed-reminders.json", "settings.json", "no-autolaunch"):
        (folder / name).write_text("{}")
    plugins = config_home / "opencode/plugins"
    plugins.mkdir(parents=True)
    (plugins / "coding-agent-status-bar.js").write_text(PLUGIN)
    return folder


def check_clean(config_home):
    """Your settings stay, for the next install."""
    folder = config_home / "coding-agent-status-bar"
    assert {path.name for path in folder.iterdir()} == {"settings.json", "no-autolaunch"}
    assert list((config_home / "opencode/plugins").iterdir()) == []


def test_removes_everything_an_older_version_left(tmp_path):
    fill(tmp_path / ".config")
    (tmp_path / ".claude").mkdir()
    settings = tmp_path / ".claude/settings.json"
    line = {"type": "command",
            "command": "/x/python -I -S /x/coding-agent-status-bar-claude.py statusline || true"}
    settings.write_text(json.dumps({"theme": "dark", "statusLine": line}))
    uninstall(tmp_path)
    check_clean(tmp_path / ".config")
    assert json.loads(settings.read_text()) == {"theme": "dark"}


def test_removes_the_login_item(tmp_path):
    folder = tmp_path / "Library/LaunchAgents"
    folder.mkdir(parents=True)
    login_item = folder / "io.github.haoyangzhang99.CodingAgentStatusBar.plist"
    login_item.write_text("")
    (folder / "com.example.other.plist").write_text("")
    assert str(login_item) in uninstall(tmp_path).stdout
    assert [path.name for path in folder.iterdir()] == ["com.example.other.plist"]


def test_follows_the_config_variables_and_cleans_the_default_folders(tmp_path):
    fill(tmp_path / ".config")
    fill(tmp_path / "xdg")
    uninstall(tmp_path, XDG_CONFIG_HOME=str(tmp_path / "xdg"))
    check_clean(tmp_path / ".config")
    check_clean(tmp_path / "xdg")


@pytest.mark.parametrize("value", ["", "relative"])
def test_ignores_an_unusable_xdg_config_home(tmp_path, value):
    fill(tmp_path / ".config")
    uninstall(tmp_path, XDG_CONFIG_HOME=value)
    check_clean(tmp_path / ".config")


def test_leaves_files_that_are_not_ours(tmp_path):
    fill(tmp_path / ".config")
    plugin = tmp_path / ".config/opencode/plugins/coding-agent-status-bar.js"
    plugin.write_text("// mine")
    (tmp_path / ".claude").mkdir()
    settings = tmp_path / ".claude/settings.json"
    settings.write_text('{"statusLine": {"type": "command", "command": "~/mine.sh"}}')
    result = uninstall(tmp_path)
    assert plugin.read_text() == "// mine" and "not created by install.sh" in result.stderr
    assert settings.read_text() == '{"statusLine": {"type": "command", "command": "~/mine.sh"}}'


SLOW_TO_QUIT = r"""
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
static volatile sig_atomic_t stop = 0;
static void quit(int signal) { stop = 1; }
int main(void) {
    signal(SIGTERM, quit);
    for (int i = 0; i < 1200 && !stop; i++) usleep(100000);
    /* Like the app writing its log as it quits. */
    usleep(1500000);
    char path[4096];
    snprintf(path, sizeof path, "%s/Library/Logs/CodingAgentStatusBar/app.log", getenv("HOME"));
    FILE *file = fopen(path, "a");
    if (file) { fputs("stopped\n", file); fclose(file); }
    return 0;
}
"""


@pytest.mark.skipif(not os.path.exists("/usr/bin/clang"), reason="needs clang")
def test_waits_for_the_app_to_quit_before_removing_its_files(tmp_path):
    """Otherwise the app could write its log again after --purge removed it."""
    source = tmp_path / "app.c"
    source.write_text(SLOW_TO_QUIT)
    program = tmp_path / "Applications/Coding Agent Status Bar.app/Contents/MacOS/CodingAgentStatusBar"
    program.parent.mkdir(parents=True)
    subprocess.run(["/usr/bin/clang", str(source), "-o", str(program)], check=True, timeout=60)
    logs = tmp_path / "Library/Logs/CodingAgentStatusBar"
    logs.mkdir(parents=True)
    app = subprocess.Popen([str(program)], env={**os.environ, "HOME": str(tmp_path)})
    try:
        time.sleep(0.3)
        result = subprocess.run(
            ["/bin/bash", str(REPO / "uninstall.sh"), "--purge"], capture_output=True, text=True,
            timeout=60, env={**os.environ, "HOME": str(tmp_path)},
        )
        assert result.returncode == 0, result.stderr
        assert app.poll() is not None, "uninstall.sh returned before the app quit"
    finally:
        app.kill()
        app.wait()
    assert not logs.exists()
    assert not program.parent.parent.parent.exists()
