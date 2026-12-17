"""Tests for the Antigravity hook script, run as Antigravity runs it:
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

SCRIPT = (
    Path(__file__).resolve().parents[3] / "integrations" / "coding-agent-status-bar-antigravity.py"
)
CONVERSATION = "0f6c1a52-7d1e-4c55-9a3e-2b8f1d9e4c11"
# What Antigravity sends, with the private fields a status file must never hold.
PAYLOAD = {
    "conversationId": CONVERSATION, "rootConversationId": CONVERSATION,
    "workspacePaths": ["/work/project"], "cwd": "/work/project",
    "transcriptPath": "/secret/transcript.jsonl", "artifactDirectoryPath": "/secret/artifacts",
    "modelName": "secret-model", "lastUserInput": "secret prompt", "hookEventName": "PreInvocation",
    "invocationNum": 0, "initialNumSteps": 1,
}
QUESTION = {
    **PAYLOAD, "hookEventName": "PreToolUse", "stepIdx": 3,
    "toolCall": {"id": "t1", "name": "ask_question", "args": {"question": "secret question"}},
}


def run(home, *args, payload=None, shell=False, env=None):
    command = [sys.executable, "-I", "-S", str(SCRIPT), *args]
    if shell:
        # "; true" stops the shell from exec'ing the script, as some shells do.
        command = ["/bin/sh", "-c", " ".join(f"'{part}'" for part in command) + "; true"]
    return subprocess.run(
        command, input="" if payload is None else json.dumps(payload),
        capture_output=True, text=True,
        env={**os.environ, **(env or {}), "HOME": str(home)}, timeout=30,
    )


@pytest.fixture
def home(tmp_path):
    (tmp_path / ".config/coding-agent-status-bar").mkdir(parents=True)
    # Never open the real app from tests.
    (tmp_path / ".config/coding-agent-status-bar/no-autolaunch").touch()
    (tmp_path / ".gemini/config").mkdir(parents=True)
    return tmp_path


def folder(home):
    return home / ".config/coding-agent-status-bar/antigravity"


def status(home, name=CONVERSATION):
    path = folder(home) / f"{name}.json"
    return json.loads(path.read_text()) if path.exists() else None


class TestEvents:
    def test_conversation_lifecycle_writes_only_status(self, home):
        for event, payload, expected in [
            ("start", PAYLOAD, "ready"), ("turn", PAYLOAD, "busy"), ("stop", PAYLOAD, "idle"),
        ]:
            result = run(home, event, payload=payload)
            assert result.returncode == 0 and result.stderr == ""
            assert status(home)["status"] == expected
        data = status(home)
        assert data == {
            "version": 1, "pid": os.getpid(), "updated": data["updated"],
            "directory": "/work/project", "status": "idle", "permission": False,
            "question": False,
        }
        run(home, "ask", payload=QUESTION)
        text = (folder(home) / f"{CONVERSATION}.json").read_text()
        assert "secret" not in text and "ask_question" not in text
        assert stat.S_IMODE(folder(home).stat().st_mode) == 0o700
        assert stat.S_IMODE((folder(home) / f"{CONVERSATION}.json").stat().st_mode) == 0o600

    def test_question_waits_for_an_answer(self, home):
        run(home, "turn", payload=PAYLOAD)
        run(home, "ask", payload=QUESTION)
        assert status(home)["question"] is True and status(home)["status"] == "busy"
        # Another model call while waiting keeps the question.
        run(home, "turn", payload=PAYLOAD)
        assert status(home)["question"] is True
        run(home, "answered", payload={**QUESTION, "hookEventName": "PostToolUse"})
        assert status(home)["question"] is False and status(home)["status"] == "busy"

    def test_time_of_the_question_stays_until_it_is_answered(self, home):
        run(home, "ask", payload=QUESTION)
        asked = status(home)["asked"]
        run(home, "turn", payload=PAYLOAD)
        assert status(home)["asked"] == asked
        run(home, "answered", payload=QUESTION)
        assert "asked" not in status(home)
        run(home, "ask", payload=QUESTION)
        assert status(home)["asked"] > asked

    def test_stop_clears_a_question(self, home):
        run(home, "ask", payload=QUESTION)
        run(home, "stop", payload={**PAYLOAD, "terminationReason": "USER_CANCELED"})
        assert status(home)["status"] == "idle" and status(home)["question"] is False

    def test_other_tools_change_nothing(self, home):
        # If Antigravity ever runs the tool hooks for every tool, only questions count.
        run(home, "turn", payload=PAYLOAD)
        other = {**QUESTION, "toolCall": {"id": "t2", "name": "run_command", "args": {}}}
        run(home, "ask", payload=other)
        assert status(home)["question"] is False
        run(home, "ask", payload={**QUESTION, "toolCall": None})
        assert status(home)["question"] is False

    def test_background_tasks_keep_it_working(self, home):
        run(home, "stop", payload={**PAYLOAD, "fullyIdle": False})
        assert status(home)["status"] == "busy"
        run(home, "stop", payload={**PAYLOAD, "fullyIdle": True})
        assert status(home)["status"] == "idle"

    @pytest.mark.parametrize("event,payload", [
        ("start", PAYLOAD), ("turn", PAYLOAD), ("answered", QUESTION), ("stop", PAYLOAD),
        ("turn", None), ("unknown", PAYLOAD), ("answered", None),
    ])
    def test_answers_never_change_what_antigravity_does(self, home, event, payload):
        result = run(home, event, payload=payload)
        assert result.returncode == 0 and result.stdout == "{}\n"

    def test_only_the_question_tool_is_let_through(self, home):
        # The question tool needs no approval, and Antigravity wants a PreToolUse decision.
        assert json.loads(run(home, "ask", payload=QUESTION).stdout) == {"decision": "allow"}
        # Never for a tool that may need your approval, even if the matcher let one through.
        command = {**QUESTION, "toolCall": {"id": "t2", "name": "run_command", "args": {}}}
        for payload in (command, {**QUESTION, "toolCall": None}, None):
            result = run(home, "ask", payload=payload)
            assert result.returncode == 0 and result.stdout == "{}\n"

    def test_subagents_are_left_to_their_conversation(self, home):
        run(home, "turn", payload=PAYLOAD)
        child = {**PAYLOAD, "conversationId": "child"}
        run(home, "stop", payload=child)
        assert status(home, "child") is None
        assert status(home)["status"] == "busy"

    def test_older_versions_without_a_root_id(self, home):
        payload = {k: v for k, v in PAYLOAD.items() if k != "rootConversationId"}
        run(home, "turn", payload=payload)
        assert status(home)["status"] == "busy"

    def test_working_directory_when_there_is_no_workspace(self, home):
        run(home, "turn", payload={**PAYLOAD, "workspacePaths": [], "cwd": "/other"})
        assert status(home)["directory"] == "/other"

    def test_session_start_keeps_this_process_status(self, home):
        run(home, "turn", payload=PAYLOAD)
        run(home, "start", payload=PAYLOAD)
        assert status(home)["status"] == "busy"

    def test_session_start_replaces_an_earlier_process_status(self, home):
        folder(home).mkdir()
        (folder(home) / f"{CONVERSATION}.json").write_text(json.dumps({"pid": 1, "status": "busy"}))
        run(home, "start", payload=PAYLOAD)
        assert status(home)["status"] == "ready" and status(home)["pid"] == os.getpid()

    def test_session_start_prunes_old_files(self, home):
        folder(home).mkdir()
        old = folder(home) / "old.json"
        old.write_text("{}")
        os.utime(old, (0, 0))
        run(home, "start", payload=PAYLOAD)
        assert not old.exists() and status(home) is not None

    def test_antigravity_process_found_behind_a_shell(self, home):
        run(home, "turn", payload=PAYLOAD, shell=True)
        assert status(home)["pid"] == os.getpid()

    @pytest.mark.parametrize("stdin", ["{", "[]", json.dumps({"cwd": "/x"}),
                                       json.dumps({"conversationId": 5}),
                                       json.dumps({"conversationId": "/../"})])
    def test_bad_input_is_ignored(self, home, stdin):
        result = subprocess.run(
            [sys.executable, "-I", "-S", str(SCRIPT), "turn"], input=stdin,
            capture_output=True, text=True, env={**os.environ, "HOME": str(home)}, timeout=30,
        )
        assert result.returncode == 0 and result.stdout == "{}\n"
        assert not folder(home).exists()


def test_launch_opens_app_in_background_unless_turned_off(home, monkeypatch):
    spec = importlib.util.spec_from_file_location("antigravity_hook", SCRIPT)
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


class TestInstall:
    # Antigravity's hooks.json names each hook; each name maps events to handlers.
    EXISTING = {
        "my-linter-hook": {
            "PostToolUse": [{"matcher": "run_command", "hooks": [
                {"type": "command", "command": "./scripts/lint.sh", "timeout": 10},
            ]}],
        },
        "audit": {"enabled": False, "Stop": [{"command": "./audit.sh"}]},
    }

    def path(self, home):
        return home / ".gemini/config/hooks.json"

    def write(self, home, data):
        self.path(home).write_text(json.dumps(data))

    def read(self, home):
        return json.loads(self.path(home).read_text())

    def test_adds_one_named_hook_keeping_others_and_is_idempotent(self, home):
        self.write(home, self.EXISTING)
        self.path(home).chmod(0o600)
        result = run(home, "install")
        assert result.returncode == 0 and "Added" in result.stdout
        config = self.read(home)
        assert {k: v for k, v in config.items() if k != "coding-agent-status-bar"} == self.EXISTING
        ours = config["coding-agent-status-bar"]
        assert set(ours) == {"SessionStart", "PreInvocation", "PreToolUse", "PostToolUse", "Stop"}
        # Tool events take matcher groups, limited to the question tool; the others a flat list.
        assert ours["PreToolUse"][0]["matcher"] == "ask_question"
        handler = ours["PreToolUse"][0]["hooks"][0]
        assert handler == {"type": "command", "command": handler["command"], "timeout": 5}
        assert handler["command"].endswith(
            f"-I -S {SCRIPT} ask || printf '%s' '{{\"decision\": \"allow\"}}'"
        )
        assert ours["PostToolUse"][0]["matcher"] == "ask_question"
        assert ours["PostToolUse"][0]["hooks"][0]["command"].startswith(sys.executable)
        assert "matcher" not in ours["Stop"][0]
        assert ours["Stop"][0]["command"].endswith(" stop || printf '%s' '{}'")
        assert ours["PreInvocation"][0]["command"].endswith(" turn || printf '%s' '{}'")
        assert stat.S_IMODE(self.path(home).stat().st_mode) == 0o600
        backup = home / ".gemini/config/hooks.json.bak-coding-agent-status-bar"
        assert json.loads(backup.read_text()) == self.EXISTING

        before = self.path(home).read_bytes()
        result = run(home, "install")
        assert "up to date" in result.stdout
        assert self.path(home).read_bytes() == before

    def test_hooks_answer_even_when_the_script_cannot_start(self, home, tmp_path):
        run(home, "install")
        ours = self.read(home)["coding-agent-status-bar"]
        commands = {
            ours["Stop"][0]["command"]: {},
            ours["PreToolUse"][0]["hooks"][0]["command"]: {"decision": "allow"},
        }
        for command, expected in commands.items():
            command = command.replace(str(SCRIPT), str(tmp_path / "gone.py"))
            result = subprocess.run(["/bin/sh", "-c", command], input="{}", capture_output=True, text=True)
            assert result.returncode == 0 and json.loads(result.stdout) == expected

    def test_replaces_a_hook_from_an_old_location(self, home):
        old = {"Stop": [{"command": "python /old/coding-agent-status-bar-antigravity.py stop"}]}
        self.write(home, {**self.EXISTING, "renamed": old})
        run(home, "install")
        config = self.read(home)
        assert "renamed" not in config and "coding-agent-status-bar" in config

    def test_uninstall_restores_hooks(self, home):
        self.write(home, self.EXISTING)
        run(home, "install")
        result = run(home, "uninstall")
        assert result.returncode == 0 and "Removed" in result.stdout
        assert self.read(home) == self.EXISTING

    def test_creates_hooks_file_when_missing(self, home):
        run(home, "install")
        assert list(self.read(home)) == ["coding-agent-status-bar"]
        assert not (home / ".gemini/config/hooks.json.bak-coding-agent-status-bar").exists()

    @pytest.mark.parametrize("content", ["{", "[]", '"hooks"'])
    def test_unexpected_file_is_left_unchanged(self, home, content):
        self.path(home).write_text(content)
        for command in ("install", "uninstall"):
            result = run(home, command)
            assert result.returncode == 1 and "left it unchanged" in result.stderr
            assert self.path(home).read_text() == content

    @staticmethod
    def module(home, monkeypatch):
        """The script as if run in a home folder, on a Mac whose /Applications is empty."""
        spec = importlib.util.spec_from_file_location("antigravity_hook", SCRIPT)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setenv("HOME", str(home))
        spec.loader.exec_module(module)
        monkeypatch.setattr(module, "ANTIGRAVITY_APPS", [
            app for app in module.ANTIGRAVITY_APPS if app.is_relative_to(home)
        ])
        return module

    def test_skips_without_antigravity(self, tmp_path, monkeypatch):
        assert self.module(tmp_path, monkeypatch).install() == 0
        assert not (tmp_path / ".gemini").exists()

    def test_finds_the_app_in_your_own_applications_folder(self, tmp_path, monkeypatch):
        (tmp_path / "Applications/Antigravity.app").mkdir(parents=True)
        assert self.module(tmp_path, monkeypatch).install() == 0
        assert (tmp_path / ".gemini/config/hooks.json").exists()


def test_hooks_and_status_files_follow_xdg_config_home(home):
    check_xdg_config_home(home, run, "antigravity", "turn", PAYLOAD, home / ".gemini/config/hooks.json")


class TestPrivateFiles(PrivateFiles):
    SCRIPT = SCRIPT
    HOOKS_FILE = ".gemini/config/hooks.json"

    def run(self, home, command):
        return run(home, command)
