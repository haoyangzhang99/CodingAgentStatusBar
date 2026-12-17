"""Tests for the Claude Code hook script, run as Claude Code runs it:
`python -I -S script <event>`."""

import importlib.util
import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from tests.unit.integrations.checks import PrivateFiles, check_xdg_config_home

SCRIPT = Path(__file__).resolve().parents[3] / "integrations" / "coding-agent-status-bar-claude.py"
PAYLOAD = {
    "session_id": "abc-123", "cwd": "/work/project", "hook_event_name": "UserPromptSubmit",
    "prompt": "secret prompt", "tool_name": "Bash", "tool_input": {"command": "secret command"},
}


def run(home, *args, payload=None, shell=False, env=None):
    command = [sys.executable, "-I", "-S", str(SCRIPT), *args]
    if shell:
        # "; true" stops the shell from exec'ing the script, as some shells do.
        command = ["/bin/sh", "-c", " ".join(f"'{part}'" for part in command) + "; true"]
    # Cursor sets CURSOR_VERSION for the hooks it runs; these tests are Claude Code's.
    base = {k: v for k, v in os.environ.items() if k != "CURSOR_VERSION"}
    return subprocess.run(
        command, input="" if payload is None else json.dumps(payload),
        capture_output=True, text=True, env={**base, **(env or {}), "HOME": str(home)},
        timeout=30,
    )


@pytest.fixture
def home(tmp_path):
    (tmp_path / ".config/coding-agent-status-bar").mkdir(parents=True)
    # Never open the real app from tests.
    (tmp_path / ".config/coding-agent-status-bar/no-autolaunch").touch()
    (tmp_path / ".claude").mkdir()
    return tmp_path


def status(home, name="abc-123"):
    path = home / ".config/coding-agent-status-bar/claude" / f"{name}.json"
    return json.loads(path.read_text()) if path.exists() else None


def flags(home):
    data = status(home)
    return data["status"], data["permission"], data["question"]


def notify(kind):
    return {**PAYLOAD, "hook_event_name": "Notification", "notification_type": kind}


class TestEvents:
    def test_turn_lifecycle_writes_only_status(self, home):
        expected = [
            ("start", PAYLOAD, ("ready", False, False)),
            ("prompt", PAYLOAD, ("busy", False, False)),
            ("pre", PAYLOAD, ("busy", False, False)),
            ("permission", PAYLOAD, ("busy", True, False)),
            # A sub-agent's tool doesn't hide the pending approval.
            ("pre", {**PAYLOAD, "tool_name": "Read"}, ("busy", True, False)),
            ("post", PAYLOAD, ("busy", False, False)),
            ("stop", PAYLOAD, ("idle", False, False)),
        ]
        for event, payload, expected_flags in expected:
            result = run(home, event, payload=payload)
            assert result.returncode == 0 and result.stdout == "" and result.stderr == ""
            assert flags(home) == expected_flags
        data = status(home)
        assert set(data) == {
            "version", "pid", "updated", "directory", "status", "permission", "question", "tool",
            "background",
        }
        assert data["pid"] == os.getpid() and data["directory"] == "/work/project"

        folder = home / ".config/coding-agent-status-bar/claude"
        text = (folder / "abc-123.json").read_text()
        assert "secret" not in text and "Bash" not in text
        assert stat.S_IMODE(folder.stat().st_mode) == 0o700
        assert stat.S_IMODE((folder / "abc-123.json").stat().st_mode) == 0o600

        run(home, "end", payload=PAYLOAD)
        assert list(folder.iterdir()) == []

    @pytest.mark.parametrize("end,payload", [
        ("post", PAYLOAD), ("stop", PAYLOAD), ("prompt", PAYLOAD),
        ("notify", notify("idle_prompt")),
    ])
    def test_a_tool_runs_until_it_or_the_turn_ends(self, home, end, payload):
        run(home, "prompt", payload=PAYLOAD)
        assert status(home)["tool"] is False
        run(home, "pre", payload=PAYLOAD)
        assert status(home)["tool"] is True
        # An approval, then its notification, comes before the tool runs.
        for event, sent in (("permission", PAYLOAD), ("notify", notify("permission_prompt"))):
            run(home, event, payload=sent)
            assert status(home)["tool"] is True
        run(home, end, payload=payload)
        assert status(home)["tool"] is False

    def test_question_tool_waits_for_an_answer(self, home):
        asks = {**PAYLOAD, "tool_name": "AskUserQuestion"}
        run(home, "prompt", payload=PAYLOAD)
        run(home, "pre", payload=asks)
        assert flags(home) == ("busy", False, True)
        run(home, "permission", payload=asks)
        assert flags(home) == ("busy", False, True)
        run(home, "post", payload=asks)
        assert flags(home) == ("busy", False, False)

    def test_the_same_approval_reported_again_keeps_its_time(self, home):
        """Claude Code also sends a notification about it a few seconds later, when a parallel tool
        may have cleared the approval."""
        run(home, "prompt", payload=PAYLOAD)
        run(home, "permission", payload=PAYLOAD)
        asked = status(home)["asked"]
        for event, payload in (
            ("notify", notify("permission_prompt")), ("pre", PAYLOAD), ("post", PAYLOAD),
            ("notify", notify("permission_prompt")),
        ):
            run(home, event, payload=payload)
            assert status(home)["asked"] == asked
        assert flags(home) == ("busy", True, False)

        # A new request gets a new time, also right after the last one.
        run(home, "permission", payload=PAYLOAD)
        assert status(home)["asked"] > asked
        for event in ("prompt", "stop"):
            run(home, event, payload=PAYLOAD)
            assert "asked" not in status(home)

    def test_a_question_is_one_request(self, home):
        asks = {**PAYLOAD, "tool_name": "AskUserQuestion"}
        run(home, "pre", payload=asks)
        asked = status(home)["asked"]
        run(home, "post", payload=PAYLOAD)
        run(home, "permission", payload=asks)
        assert status(home)["asked"] == asked and flags(home) == ("busy", False, True)
        run(home, "post", payload=asks)
        run(home, "pre", payload=asks)
        assert status(home)["asked"] > asked

    def test_a_dialog_is_a_new_request(self, home):
        run(home, "permission", payload=PAYLOAD)
        asked = status(home)["asked"]
        run(home, "notify", payload=notify("elicitation_dialog"))
        assert status(home)["asked"] > asked

    @pytest.mark.parametrize("kind,expected", [
        ("permission_prompt", ("busy", True, False)),
        ("elicitation_dialog", ("busy", False, True)),
        ("elicitation_url_dialog", ("busy", False, True)),
        ("auth_success", ("busy", False, False)),
    ])
    def test_notifications_that_need_you(self, home, kind, expected):
        run(home, "prompt", payload=PAYLOAD)
        run(home, "notify", payload=notify(kind))
        assert flags(home) == expected

    def test_idle_notification_clears_an_interrupted_turn(self, home):
        run(home, "permission", payload=PAYLOAD)
        run(home, "notify", payload=notify("idle_prompt"))
        assert flags(home) == ("ready", False, False)

    @pytest.mark.parametrize("kind", ["idle_prompt", "permission_prompt"])
    def test_late_notification_keeps_a_finished_turn(self, home, kind):
        run(home, "permission", payload=PAYLOAD)
        run(home, "stop", payload=PAYLOAD)
        before = status(home)
        run(home, "notify", payload=notify(kind))
        assert status(home) == before

    def test_background_task_keeps_the_session_working(self, home):
        """A command run with run_in_background, such as a render, outlives the turn. Claude Code
        starts a new turn when it ends, and that turn's Stop lists no running task."""
        task = {"id": "b1", "type": "shell", "status": "running", "command": "secret command"}
        stop = {**PAYLOAD, "hook_event_name": "Stop", "background_tasks": [task]}
        run(home, "prompt", payload=PAYLOAD)
        run(home, "stop", payload=stop)
        assert flags(home) == ("busy", False, False) and status(home)["background"] is True
        assert "secret" not in json.dumps(status(home))
        # A background sub-agent's tools run in the same session; they keep it working.
        for event in ("pre", "post"):
            run(home, event, payload={**PAYLOAD, "agent_id": "a1"})
            assert flags(home) == ("busy", False, False) and status(home)["background"] is True
        # Claude waits for you meanwhile, and a late approval notice belongs to the ended turn.
        for kind in ("idle_prompt", "permission_prompt"):
            run(home, "notify", payload=notify(kind))
            assert flags(home) == ("busy", False, False)
        # The task's end wakes Claude with a new turn.
        run(home, "prompt", payload=PAYLOAD)
        assert flags(home) == ("busy", False, False) and status(home)["background"] is False
        run(home, "stop", payload={**stop, "background_tasks": []})
        assert flags(home) == ("idle", False, False) and status(home)["background"] is False

    @pytest.mark.parametrize("tasks", [
        [{"id": "b1", "type": "shell", "status": "completed"}],
        [{"id": "a1", "type": "subagent", "status": "killed"}],
        "running", [None, "running"], None,
    ])
    def test_stop_without_running_background_tasks_is_done(self, home, tasks):
        run(home, "prompt", payload=PAYLOAD)
        run(home, "stop", payload={**PAYLOAD, "background_tasks": tasks})
        assert flags(home) == ("idle", False, False) and status(home)["background"] is False

    def test_any_running_background_task_counts(self, home):
        tasks = [
            {"id": "b1", "type": "shell", "status": "completed"},
            {"id": "a1", "type": "subagent", "status": "running"},
        ]
        run(home, "stop", payload={**PAYLOAD, "background_tasks": tasks})
        assert flags(home) == ("busy", False, False) and status(home)["background"] is True

    def test_new_process_forgets_background_tasks(self, home):
        tasks = [{"id": "b1", "type": "shell", "status": "running"}]
        folder = home / ".config/coding-agent-status-bar/claude"
        folder.mkdir()
        (folder / "abc-123.json").write_text(json.dumps(
            {"pid": 1, "status": "busy", "background": True}
        ))
        run(home, "start", payload={**PAYLOAD, "source": "resume"})
        assert flags(home) == ("ready", False, False) and status(home)["background"] is False
        run(home, "stop", payload={**PAYLOAD, "background_tasks": tasks})
        assert status(home)["background"] is True

    def test_failed_turn_ends_like_stop(self, home):
        run(home, "prompt", payload=PAYLOAD)
        run(home, "stop", payload={**PAYLOAD, "hook_event_name": "StopFailure", "error": "rate_limit"})
        assert flags(home) == ("idle", False, False)

    def test_session_start_keeps_this_process_status(self, home):
        run(home, "prompt", payload=PAYLOAD)
        run(home, "start", payload={**PAYLOAD, "source": "startup"})
        assert status(home)["status"] == "busy"

    def test_session_start_replaces_an_earlier_process_status(self, home):
        folder = home / ".config/coding-agent-status-bar/claude"
        folder.mkdir()
        (folder / "abc-123.json").write_text(json.dumps({"pid": 1, "status": "busy"}))
        run(home, "start", payload={**PAYLOAD, "source": "resume"})
        assert status(home)["status"] == "ready" and status(home)["pid"] == os.getpid()

    def test_compaction_changes_nothing(self, home):
        run(home, "start", payload={**PAYLOAD, "source": "compact"})
        assert status(home) is None

    @pytest.mark.parametrize("payload,env", [
        ({**PAYLOAD, "cursor_version": "3.25.9"}, None),
        (PAYLOAD, {"CURSOR_VERSION": "3.25.9"}),
    ])
    def test_cursor_chats_are_left_to_the_cursor_hooks(self, home, payload, env):
        for event in ("start", "prompt", "permission", "stop"):
            result = run(home, event, payload=payload, env=env)
            assert result.returncode == 0 and result.stdout == ""
        assert status(home) is None

    def test_claude_process_found_behind_a_shell(self, home):
        run(home, "prompt", payload=PAYLOAD, shell=True)
        assert status(home)["pid"] == os.getpid()

    @pytest.mark.parametrize("stdin", ["{", "[]", json.dumps({"cwd": "/x"}),
                                       json.dumps({"session_id": 5}), json.dumps({"session_id": "/../"})])
    def test_bad_input_is_ignored(self, home, stdin):
        result = subprocess.run(
            [sys.executable, "-I", "-S", str(SCRIPT), "prompt"], input=stdin,
            capture_output=True, text=True, env={**os.environ, "HOME": str(home)}, timeout=30,
        )
        assert result.returncode == 0 and result.stdout == ""
        assert not (home / ".config/coding-agent-status-bar/claude").exists()


def test_launch_opens_app_in_background_unless_turned_off(home, monkeypatch):
    spec = importlib.util.spec_from_file_location("claude_hook", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "CONFIG_DIR", home / ".config/coding-agent-status-bar")
    popen = MagicMock()
    monkeypatch.setattr(module.subprocess, "Popen", popen)
    module.launch_app()
    popen.assert_not_called()

    (home / ".config/coding-agent-status-bar/no-autolaunch").unlink()
    module.launch_app()
    args = popen.call_args.args[0]
    assert args[:2] == ["/bin/sh", "-c"] and "/usr/bin/open -g -b" in args[2]
    assert args[4] == "io.github.haoyangzhang99.CodingAgentStatusBar"
    assert popen.call_args.kwargs["start_new_session"] is True


class TestOldStatusLine:
    """Earlier versions set this script as Claude Code's status line, to learn usage. Until you
    reinstall, Claude Code keeps running it."""

    @pytest.mark.parametrize("stdin", [
        json.dumps({**PAYLOAD, "rate_limits": {"five_hour": {"used_percentage": 5, "resets_at": 9e9}}}),
        "{", "", "[]",
    ])
    def test_prints_and_writes_nothing(self, home, stdin):
        before = sorted(home.rglob("*"))
        result = subprocess.run(
            [sys.executable, "-I", "-S", str(SCRIPT), "statusline"], input=stdin,
            capture_output=True, text=True, env={**os.environ, "HOME": str(home)}, timeout=30,
        )
        assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
        assert sorted(home.rglob("*")) == before


class TestInstall:
    EXISTING = {
        "theme": "dark",
        "permissions": {"allow": ["Bash(ls)"]},
        "hooks": {
            "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "lint.sh"}]}],
        },
    }

    def write(self, home, data):
        (home / ".claude/settings.json").write_text(json.dumps(data))

    def read(self, home):
        return json.loads((home / ".claude/settings.json").read_text())

    def test_adds_hooks_keeping_other_settings_and_is_idempotent(self, home):
        self.write(home, self.EXISTING)
        (home / ".claude/settings.json").chmod(0o600)
        result = run(home, "install")
        assert result.returncode == 0 and "Added" in result.stdout
        settings = self.read(home)
        assert settings["theme"] == "dark" and settings["permissions"] == self.EXISTING["permissions"]
        hooks = settings["hooks"]
        assert set(hooks) == {
            "SessionStart", "UserPromptSubmit", "PreToolUse", "PermissionRequest", "PostToolUse",
            "PostToolUseFailure", "Notification", "Stop", "StopFailure", "SessionEnd",
        }
        assert hooks["PreToolUse"][0] == self.EXISTING["hooks"]["PreToolUse"][0]
        ours = hooks["PreToolUse"][1]
        assert ours["matcher"] == "*"
        assert ours["hooks"][0]["command"].endswith(f"-I -S {SCRIPT} pre || true")
        assert ours["hooks"][0]["timeout"] == 3
        assert "idle_prompt" in hooks["Notification"][0]["matcher"]
        assert "matcher" not in hooks["Stop"][0]
        assert hooks["StopFailure"][0]["hooks"][0]["command"].endswith(" stop || true")
        assert "statusLine" not in settings and "status line" not in result.stdout
        assert stat.S_IMODE((home / ".claude/settings.json").stat().st_mode) == 0o600
        backup = home / ".claude/settings.json.bak-coding-agent-status-bar"
        assert json.loads(backup.read_text()) == self.EXISTING

        before = (home / ".claude/settings.json").read_bytes()
        result = run(home, "install")
        assert "up to date" in result.stdout
        assert (home / ".claude/settings.json").read_bytes() == before

    def test_hooks_never_block_when_the_script_cannot_start(self, home, tmp_path):
        # Python exits 2 when it can't open the script, and a hook that exits 2 blocks Claude Code.
        run(home, "install")
        for groups in self.read(home)["hooks"].values():
            command = groups[0]["hooks"][0]["command"].replace(str(SCRIPT), str(tmp_path / "gone.py"))
            result = subprocess.run(["/bin/sh", "-c", command], input="{}", capture_output=True, text=True)
            assert result.returncode == 0 and result.stdout == ""

    def test_updates_hooks_installed_without_the_guard(self, home):
        old = {"type": "command", "command": f"{sys.executable} -I -S {SCRIPT} prompt", "timeout": 3}
        self.write(home, {"hooks": {"UserPromptSubmit": [{"hooks": [old]}]}})
        assert "Added" in run(home, "install").stdout
        commands = [h["command"] for g in self.read(home)["hooks"]["UserPromptSubmit"] for h in g["hooks"]]
        assert commands == [f"{sys.executable} -I -S {SCRIPT} prompt || true"]

    # A moved folder, or hooks installed before the app was renamed from OpenCode Status Bar.
    @pytest.mark.parametrize("name", ["coding-agent-status-bar-claude.py", "opencode-status-bar-claude.py"])
    def test_replaces_and_removes_hooks_from_an_old_location(self, home, name):
        old = {"type": "command", "command": f"python /old/{name} stop"}
        self.write(home, {"hooks": {"Stop": [{"hooks": [old]}]}})
        run(home, "install")
        commands = [h["command"] for g in self.read(home)["hooks"]["Stop"] for h in g["hooks"]]
        assert len(commands) == 1 and str(SCRIPT) in commands[0]

        self.write(home, {"theme": "dark", "hooks": {"Stop": [{"hooks": [old]}]}})
        run(home, "uninstall")
        assert self.read(home) == {"theme": "dark"}

    def test_keeps_the_backup_made_under_the_previous_name(self, home):
        self.write(home, {"theme": "dark"})
        legacy = home / ".claude/settings.json.bak-opencode-status-bar"
        legacy.write_text('{"original": true}')
        run(home, "install")
        backup = home / ".claude/settings.json.bak-coding-agent-status-bar"
        assert not legacy.exists() and json.loads(backup.read_text()) == {"original": True}

    @pytest.mark.parametrize("existing", [EXISTING, {"theme": "dark"}])
    def test_uninstall_restores_settings(self, home, existing):
        self.write(home, existing)
        run(home, "install")
        result = run(home, "uninstall")
        assert result.returncode == 0
        assert self.read(home) == existing

    def test_creates_settings_file_when_missing(self, home):
        run(home, "install")
        assert len(self.read(home)["hooks"]) == 10
        assert not (home / ".claude/settings.json.bak-coding-agent-status-bar").exists()

    @pytest.mark.parametrize("content", ["{", "[]", '{"hooks": []}', '{"hooks": {"Stop": {}}}'])
    def test_unexpected_file_is_left_unchanged(self, home, content):
        (home / ".claude/settings.json").write_text(content)
        for command in ("install", "uninstall"):
            result = run(home, command)
            assert result.returncode == 1 and "left it unchanged" in result.stderr
            assert (home / ".claude/settings.json").read_text() == content

    def test_skips_without_claude_code(self, tmp_path):
        result = run(tmp_path, "install")
        assert result.returncode == 0 and "Claude Code not found" in result.stdout
        assert not (tmp_path / ".claude").exists()

    # As each version wrote it: now, before the "|| true" guard, and under the app's old name.
    OUR_STATUS_LINES = [
        f"{sys.executable} -I -S {SCRIPT} statusline || true",
        "'/My Repo/.venv/bin/python' -I -S '/My Repo/integrations/coding-agent-status-bar-claude.py' statusline || true",
        "/old/.venv/bin/python -I -S /old/coding-agent-status-bar-claude.py statusline",
        "python /old/opencode-status-bar-claude.py statusline",
    ]
    # Yours, even if it mentions or runs our script.
    OTHER_STATUS_LINES = [
        {"type": "command", "command": "~/.claude/my-status-line.sh", "padding": 0},
        {"type": "command", "command": "~/mine.sh; python -I -S /x/coding-agent-status-bar-claude.py statusline || true"},
        {"type": "command", "command": "~/mine.sh --after /x/coding-agent-status-bar-claude.py statusline"},
        {"type": "command", "command": "python /x/coding-agent-status-bar-claude.py statusline | ~/mine.sh"},
        {"type": "command", "command": "echo 'unclosed coding-agent-status-bar-claude.py statusline"},
        {"type": "command"},
        "coding-agent-status-bar-claude.py statusline",
        None,
    ]

    @pytest.mark.parametrize("line", OUR_STATUS_LINES)
    @pytest.mark.parametrize("command", ["install", "uninstall"])
    def test_removes_the_status_line_it_once_added(self, home, command, line):
        self.write(home, {"theme": "dark", "statusLine": {"type": "command", "command": line}})
        result = run(home, command)
        assert result.returncode == 0 and "Removed the old usage status line" in result.stdout
        settings = self.read(home)
        assert "statusLine" not in settings and settings["theme"] == "dark"
        assert ("hooks" in settings) is (command == "install")

    @pytest.mark.parametrize("line", OTHER_STATUS_LINES)
    def test_never_touches_another_status_line(self, home, line):
        self.write(home, {"statusLine": line})
        for command in ("install", "uninstall"):
            result = run(home, command)
            assert result.returncode == 0 and "status line" not in result.stdout
            assert self.read(home)["statusLine"] == line
        assert self.read(home) == {"statusLine": line}

    @pytest.mark.parametrize("command", ["install", "uninstall"])
    @pytest.mark.parametrize("content", [None, "{", "{}"])
    def test_removes_old_usage_files(self, home, command, content):
        if content is not None:
            (home / ".claude/settings.json").write_text(content)
        folder = home / ".config/coding-agent-status-bar"
        for name in ("claude-usage.json", "dismissed-reminders.json", "settings.json"):
            (folder / name).write_text("{}")
        run(home, command)
        assert {path.name for path in folder.iterdir()} == {"no-autolaunch", "settings.json"}


class TestConfigFolders:
    """CLAUDE_CONFIG_DIR moves Claude Code's settings, and XDG_CONFIG_HOME the status files."""

    OLD_LINE = {"type": "command", "command": f"python -I -S {SCRIPT} statusline || true"}

    def test_hooks_go_to_claude_config_dir(self, home):
        work = home / "work-claude"
        work.mkdir()
        env = {"CLAUDE_CONFIG_DIR": str(work)}
        # Before, the app always used ~/.claude, whatever CLAUDE_CONFIG_DIR was.
        default = home / ".claude/settings.json"
        default.write_text(json.dumps({"theme": "dark", "statusLine": self.OLD_LINE}))
        assert run(home, "install", env=env).returncode == 0
        assert len(json.loads((work / "settings.json").read_text())["hooks"]) == 10
        assert json.loads(default.read_text()) == {"theme": "dark"}

    def test_another_profile_changes_only_when_named(self, home):
        profile = home / ".claude-b/settings.json"
        profile.parent.mkdir()
        mine = {"theme": "dark", "env": {"KEY": "value"}}
        profile.write_text(json.dumps({**mine, "statusLine": self.OLD_LINE}))
        before = profile.read_bytes()
        run(home, "install")
        assert profile.read_bytes() == before
        run(home, "install", env={"CLAUDE_CONFIG_DIR": str(profile.parent)})
        settings = json.loads(profile.read_text())
        assert len(settings.pop("hooks")) == 10 and settings == mine

    def test_uninstall_also_cleans_the_default_folder(self, home):
        work = home / "work-claude"
        work.mkdir()
        run(home, "install")
        run(home, "install", env={"CLAUDE_CONFIG_DIR": str(work)})
        assert run(home, "uninstall", env={"CLAUDE_CONFIG_DIR": str(work)}).returncode == 0
        for folder in (work, home / ".claude"):
            assert json.loads((folder / "settings.json").read_text()) == {}

    def test_missing_claude_config_dir_is_skipped(self, home):
        result = run(home, "install", env={"CLAUDE_CONFIG_DIR": str(home / "missing")})
        assert result.returncode == 0 and "Claude Code not found" in result.stdout
        assert not (home / "missing").exists() and not (home / ".claude/settings.json").exists()


def test_hooks_and_status_files_follow_xdg_config_home(home):
    check_xdg_config_home(home, run, "claude", "prompt", PAYLOAD, home / ".claude/settings.json")


def test_other_empty_groups_stay(home):
    """Groups with no handlers aren't ours to remove, and a file without our hooks isn't
    rewritten."""
    path = home / ".claude/settings.json"
    content = json.dumps({"hooks": {"Stop": [{"hooks": []}], "PreToolUse": [{"matcher": "x"}]}})
    path.write_text(content)
    assert run(home, "uninstall").returncode == 0
    assert path.read_text() == content
    assert not path.with_name(path.name + ".bak-coding-agent-status-bar").exists()
    assert run(home, "install").returncode == 0
    assert run(home, "uninstall").returncode == 0
    assert json.loads(path.read_text()) == json.loads(content)


class TestPrivateFiles(PrivateFiles):
    SCRIPT = SCRIPT
    HOOKS_FILE = ".claude/settings.json"
    BACKUPS = (".bak-coding-agent-status-bar", ".bak-opencode-status-bar")

    def run(self, home, command):
        return run(home, command)

    def test_tightens_the_backup_in_the_default_folder_too(self, home, hooks_file):
        """Earlier versions only used that folder, even with CLAUDE_CONFIG_DIR set."""
        hooks_file.chmod(0o600)
        self.backup(hooks_file).write_text("old")
        self.backup(hooks_file).chmod(0o644)
        (home / "other").mkdir()
        run(home, "install", env={"CLAUDE_CONFIG_DIR": str(home / "other")})
        assert stat.S_IMODE(self.backup(hooks_file).stat().st_mode) == 0o600
