"""Tests for install.sh and uninstall.sh: real installs, with the real uv and compiler, in a
temporary home folder. A stand-in for `open` keeps them from starting any app."""

import json
import os
import pwd
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from tests.unit.integrations.checks import commands

REPO = Path(__file__).resolve().parents[3]
# How many hooks each app gets.
EVENTS = {"claude": 10, "codex": 8, "antigravity": 5, "cursor": 6}
APP = "Applications/Coding Agent Status Bar.app"
EXECUTABLE = f"{APP}/Contents/MacOS/CodingAgentStatusBar"
DATA = ".local/share/coding-agent-status-bar"
PLUGIN = ".config/opencode/plugins/coding-agent-status-bar.js"
SESSION = {"session_id": "abc", "cwd": "/work/project"}
OPENCODE = Path("/Applications/OpenCode.app").exists()

pytestmark = [
    pytest.mark.skipif(
        sys.platform != "darwin" or not (shutil.which("uv") and shutil.which("clang")),
        reason="needs macOS, uv and clang",
    ),
    pytest.mark.timeout(300),
]


@pytest.fixture(scope="session")
def uv_folders():
    """The real uv's folders, so that each temporary home doesn't download Python again."""
    def folder(*args):
        # conftest.py points HOME at a temporary folder.
        env = {**os.environ, "HOME": pwd.getpwuid(os.getuid()).pw_dir}
        return subprocess.run(
            ["uv", *args], env=env, check=True, capture_output=True, text=True, timeout=60,
        ).stdout.strip()

    return {"UV_CACHE_DIR": folder("cache", "dir"), "UV_PYTHON_INSTALL_DIR": folder("python", "dir")}


class Home:
    """A temporary home folder of someone who uses all four agents that have hooks, with another
    Claude Code profile, and a folder with the project."""

    def __init__(self, path, uv_folders):
        self.path = path / "home"
        self.clone = path / "my clone"
        self.opened = path / "opened"
        self.bin = path / "bin"
        self.bin.mkdir()
        self.command("open", f'printf "%s\\n" "$*" >>"{self.opened}"')
        tools = [Path(shutil.which("uv")).parent, "/usr/bin", "/bin", "/usr/sbin", "/sbin"]
        self.env = {
            "HOME": str(self.path), "CFFIXED_USER_HOME": str(self.path),
            "PATH": ":".join(map(str, [self.bin, *tools])),
            "TMPDIR": os.environ.get("TMPDIR", "/tmp"), **uv_folders,
        }
        for folder in (".claude", ".claude-work", ".codex", ".cursor", ".gemini/config"):
            (self.path / folder).mkdir(parents=True)
        self.hooks_files = {
            "claude": self.path / ".claude/settings.json",
            "codex": self.path / ".codex/hooks.json",
            "antigravity": self.path / ".gemini/config/hooks.json",
            "cursor": self.path / ".cursor/hooks.json",
        }
        mine = {"hooks": [{"type": "command", "command": "my-hook"}]}
        self.hooks_files["claude"].write_text(json.dumps({"theme": "dark", "hooks": {"Stop": [mine]}}))
        self.hooks_files["codex"].write_text(json.dumps({"hooks": {"Stop": [mine]}}))
        self.copy_project()

    def copy_project(self):
        shutil.copytree(
            REPO, self.clone,
            ignore=shutil.ignore_patterns(".git", ".venv", "node_modules", "__pycache__", ".*_cache"),
        )

    def command(self, name, script):
        """Put a stand-in for a command first in PATH."""
        path = self.bin / name
        path.write_text(f"#!/bin/bash\n{script}\n")
        path.chmod(0o755)

    def run(self, *command, check=True, input=None, **env):
        result = subprocess.run(
            [str(part) for part in command], env={**self.env, **env}, input=input,
            capture_output=True, text=True, timeout=240,
        )
        assert not check or result.returncode == 0, result.stdout + result.stderr
        return result

    def install(self, *args, source=None, **kwargs):
        return self.run("/bin/bash", (source or self.clone) / "install.sh", *args, **kwargs)

    def uninstall(self, *args, source, **kwargs):
        return self.run("/bin/bash", source / "uninstall.sh", *args, **kwargs)

    @property
    def data(self):
        return self.path / DATA

    def ours(self, path):
        return [c for c in commands(json.loads(path.read_text())) if "coding-agent-status-bar" in c]

    def check_hooks(self, data=None):
        """Every app has each of its hooks once, running the installed copy."""
        data = data or self.data
        for name, path in [
            *self.hooks_files.items(), ("claude", self.path / ".claude-work/settings.json"),
        ]:
            if not path.exists():
                continue
            found = self.ours(path)
            assert len(found) == EVENTS[name]
            for command in found:
                assert str(data / ".venv/bin/python") in command
                assert str(data / f"integrations/coding-agent-status-bar-{name}.py") in command
                assert str(self.clone) not in command
        assert "my-hook" in self.hooks_files["claude"].read_text()
        assert "my-hook" in self.hooks_files["codex"].read_text()

    def check_works(self):
        """The app loads, and a hook run the way Claude Code runs it reports its session."""
        assert "Python imports: OK" in self.run(self.path / EXECUTABLE, "--check").stdout
        config = self.path / ".config/coding-agent-status-bar"
        shutil.rmtree(config / "claude", ignore_errors=True)
        [command] = [c for c in self.ours(self.hooks_files["claude"]) if " prompt ||" in c]
        result = self.run("/bin/sh", "-c", command, input=json.dumps(SESSION))
        assert result.stderr == ""
        status = json.loads((config / "claude/abc.json").read_text())
        assert (status["status"], status["directory"]) == ("busy", "/work/project")

    def check_no_leftovers(self):
        assert [p.name for p in self.data.parent.iterdir()] == [self.data.name]

    def install_from_clone(self):
        """What the versions before 1.0 set up: everything runs from the project folder."""
        for name in EVENTS:
            script = self.clone / f"integrations/coding-agent-status-bar-{name}.py"
            self.run(sys.executable, script, "install")
            if name == "claude":
                self.run(sys.executable, script, "install",
                         CLAUDE_CONFIG_DIR=str(self.path / ".claude-work"))
        (self.path / EXECUTABLE).parent.mkdir(parents=True)
        (self.path / EXECUTABLE).write_text("old app")
        config = self.path / ".config/coding-agent-status-bar"
        config.mkdir(parents=True, exist_ok=True)
        (config / "settings.json").write_text('{"version": 2, "refresh": false}')
        (config / "no-autolaunch").touch()


@pytest.fixture
def home(tmp_path, uv_folders):
    return Home(tmp_path, uv_folders)


def test_fresh_install_outlives_the_project_folder(home):
    result = home.install()
    assert "you can delete it" in result.stdout and str(home.clone) in result.stdout
    assert "Codex: trust the hooks" in result.stdout and "AGAIN" not in result.stdout
    assert "OpenCode" not in result.stderr
    assert home.opened.read_text().splitlines() == [str(home.path / APP)]

    shutil.rmtree(home.clone)
    home.check_hooks()
    home.check_works()
    home.check_no_leftovers()
    # Other Claude Code profiles are left alone until you add the hooks there.
    assert not (home.path / ".claude-work/settings.json").exists()
    if not OPENCODE:
        assert not (home.path / ".config/opencode").exists()

    home.run(
        home.data / ".venv/bin/python",
        home.data / "integrations/coding-agent-status-bar-claude.py", "install",
        CLAUDE_CONFIG_DIR=str(home.path / ".claude-work"),
    )
    work, default = home.path / ".claude-work/settings.json", home.hooks_files["claude"]
    assert sorted(home.ours(work)) == sorted(home.ours(default))


def test_app_loads_python_through_the_link_that_follows_upgrades(home):
    """uv keeps a folder for each Python patch version, such as cpython-3.12.14-macos-aarch64-none,
    and a link for the minor version that `uv python upgrade` moves to the next one. The
    environment uses the link, and so must the app, or it stops starting once the old version is
    removed."""
    result = home.install("--no-launch", CLAUDE_CONFIG_DIR=f"{home.path}/.claude/")
    config = (home.data / ".venv/pyvenv.cfg").read_text()
    [python_home] = [line[len("home = "):] for line in config.splitlines() if line.startswith("home = ")]
    loads = home.run("/usr/bin/otool", "-L", home.path / EXECUTABLE).stdout
    [library] = [line.split()[0] for line in loads.splitlines() if "libpython" in line]
    assert Path(library).parent == Path(python_home).parent / "lib"
    assert "LC_RPATH" not in home.run("/usr/bin/otool", "-l", home.path / EXECUTABLE).stdout
    home.check_works()
    # A trailing slash names the same Claude Code folder, which gets its hooks once.
    assert "Claude Code hooks in" not in result.stdout


def test_upgrade_moves_everything_out_of_the_project_folder(home):
    home.install_from_clone()
    old_plugin = home.path / PLUGIN
    old_plugin.parent.mkdir(parents=True)
    old_plugin.write_text(
        "// Installed by Coding Agent Status Bar. Re-run install.sh if you move the project folder.\n"
        f'export {{ default }} from "file://{home.clone}/integrations/coding-agent-status-bar.js";\n'
    )
    before = {name: len(home.ours(path)) for name, path in home.hooks_files.items()}
    work = home.path / ".claude-work/settings.json"
    result = home.install("--no-launch")
    assert not home.opened.exists()
    assert "TRUST THE HOOKS AGAIN" in result.stdout
    assert "Your previous version did run from its project folder" in result.stdout

    shutil.rmtree(home.clone)
    home.check_hooks()
    assert {name: len(home.ours(path)) for name, path in home.hooks_files.items()} == before
    assert sorted(home.ours(work)) == sorted(home.ours(home.hooks_files["claude"]))
    assert json.loads(home.hooks_files["claude"].read_text())["theme"] == "dark"
    config = home.path / ".config/coding-agent-status-bar"
    assert json.loads((config / "settings.json").read_text()) == {"version": 2, "refresh": False}
    assert (config / "no-autolaunch").exists()
    assert str(home.data) in old_plugin.read_text() and "my clone" not in old_plugin.read_text()
    home.check_works()
    home.check_no_leftovers()


def test_reinstalling_from_the_installed_copy_keeps_hooks_running(home):
    """The hooks' commands stay the same, so Codex keeps trusting them, and a session that's
    running meanwhile never misses its script."""
    home.install("--no-launch")
    shutil.rmtree(home.clone)
    files = {path: path.read_bytes() for path in home.hooks_files.values()}
    (home.data / "from-the-old-version").touch()
    [command] = [c for c in home.ours(home.hooks_files["codex"]) if " prompt ||" in c]
    done, problems, runs = threading.Event(), [], 0

    def session():
        nonlocal runs
        while not done.is_set():
            result = home.run("/bin/sh", "-c", command, input=json.dumps(SESSION), check=False)
            runs += 1
            if result.returncode or result.stderr or result.stdout:
                problems.append(result)

    thread = threading.Thread(target=session)
    thread.start()
    try:
        result = home.install("--no-launch", source=home.data)
    finally:
        done.set()
        thread.join()
    assert runs > 5 and problems == []
    assert "trust" not in result.stdout.lower() and "delete" not in result.stdout
    assert {path: path.read_bytes() for path in home.hooks_files.values()} == files
    assert not (home.data / "from-the-old-version").exists()
    home.check_works()
    home.check_no_leftovers()


@pytest.mark.parametrize(
    "problem", ["download", "build", "app", "killed", "killed after the swap", "killed after the move"],
)
def test_failed_install_leaves_the_previous_version(home, problem):
    home.install("--no-launch")
    files = {path: path.read_bytes() for path in home.hooks_files.values()}
    (home.data / "previous").touch()
    executable = (home.path / EXECUTABLE).read_bytes()
    if problem == "download":
        home.command("uv", "echo offline >&2; exit 1")
    elif problem == "build":
        (home.clone / "integrations/launcher.m").write_text("not a program")
    elif problem == "app":
        # The very last step: everything else is in place already.
        home.command("mv", 'case "$1" in */.coding*.app) exit 1;; esac; exec /bin/mv "$@"')
    elif problem == "killed":
        home.command("codesign", "kill -TERM $PPID; sleep 1")
    else:
        # Stopped between two steps: the files are swapped, and the previous app is set aside or
        # not yet.
        app = home.path / APP
        before = "after the swap" in problem
        home.command("mv", f'if [ "$1" = "{app}" ]; then {"" if before else "/bin/mv \"$@\"; "}'
                           'kill -TERM $PPID; sleep 1; exit 1; fi; exec /bin/mv "$@"')
    result = home.install(check=False)
    assert result.returncode != 0
    assert "still works" in result.stderr
    assert (home.data / "previous").exists()
    assert (home.path / EXECUTABLE).read_bytes() == executable
    assert {path: path.read_bytes() for path in home.hooks_files.values()} == files
    home.check_works()
    home.check_no_leftovers()


def test_leftovers_of_a_killed_install_are_removed_unless_they_may_be_needed(home):
    home.install("--no-launch")
    share = home.path / ".local/share"
    stale, keep, recent = (share / f".coding-agent-status-bar.{name}" for name in ("aaaaaa", "bbbbbb", "cccccc"))
    for folder in (stale, keep, recent):
        (folder / "new").mkdir(parents=True)
    (keep / "previous").mkdir()
    for folder in (stale, keep):
        os.utime(folder, (time.time() - 7200,) * 2)
    # A previous app set aside by a killed install: needed only while its files are kept.
    aside = {name: home.path / f"Applications/.CodingAgentStatusBar-previous-{folder.name}.app"
             for name, folder in (("orphan", share / ".coding-agent-status-bar.zzzzzz"), ("kept", keep))}
    for app in aside.values():
        app.mkdir()
    home.install("--no-launch", source=home.data)
    assert not stale.exists() and keep.exists() and recent.exists()
    assert not aside["orphan"].exists() and aside["kept"].exists()


def test_failed_first_install_leaves_nothing(home):
    home.command("mv", 'case "$1" in */.coding*.app) exit 1;; esac; exec /bin/mv "$@"')
    result = home.install(check=False)
    assert result.returncode != 0 and "still works" not in result.stderr
    assert list((home.path / ".local/share").iterdir()) == []
    assert list((home.path / "Applications").iterdir()) == []
    assert not any(home.ours(p) for p in home.hooks_files.values() if p.exists())


def test_follows_xdg_data_home(home):
    """A folder with a space, moving there from the default one."""
    home.install("--no-launch")
    moved = home.path / "my data"
    home.install("--no-launch", XDG_DATA_HOME=str(moved))
    assert not home.data.exists()
    home.check_hooks(moved / "coding-agent-status-bar")
    home.check_works()
    home.uninstall(source=moved / "coding-agent-status-bar", XDG_DATA_HOME=str(moved))
    assert list(moved.iterdir()) == []
    # The XDG rules say to ignore a relative path.
    home.install("--no-launch", XDG_DATA_HOME="relative")
    home.check_hooks()


def test_adds_opencode_once_it_is_installed(home):
    home.install("--no-launch")
    plugin = home.path / PLUGIN
    if not OPENCODE:
        assert not plugin.exists()
    (home.path / "Applications/OpenCode.app").mkdir()
    plugin.parent.mkdir(parents=True, exist_ok=True)
    plugin.write_text("// mine")
    result = home.install("--no-launch", source=home.data)
    assert "OpenCode: quit it fully" in result.stdout and "unrelated" in result.stderr
    assert str(home.data / "integrations/coding-agent-status-bar.js") in plugin.read_text()
    assert [p.read_text() for p in plugin.parent.glob("*.backup-*")] == ["// mine"]


@pytest.mark.parametrize("from_clone", [True, False])
def test_uninstall_leaves_nothing_behind(home, from_clone):
    before = {path: json.loads(path.read_text()) for path in home.hooks_files.values() if path.exists()}
    home.install("--no-launch")
    home.run(
        home.data / ".venv/bin/python",
        home.data / "integrations/coding-agent-status-bar-claude.py", "install",
        CLAUDE_CONFIG_DIR=str(home.path / ".claude-work"),
    )
    home.check_works()
    support = home.path / "Library/Application Support/Coding Agent Status Bar"
    support.mkdir(parents=True)
    if not from_clone:
        shutil.rmtree(home.clone)
    home.uninstall("--purge", source=home.clone if from_clone else home.data)
    assert {path: json.loads(path.read_text()) for path in before} == before
    left = [
        p for p in home.path.rglob("*")
        if p.is_file() and p not in before and "bak-coding-agent-status-bar" not in p.name
    ]
    assert not any("status-bar" in path.read_text() for path in left), left
    assert not support.exists() and support.parent.exists()
    assert not home.data.exists() and not (home.path / APP).exists()
    assert not (home.path / ".config/coding-agent-status-bar").exists()


def test_uninstall_without_an_installed_copy_uses_the_python_of_macos(home):
    """Such as after the installed copy was deleted by hand."""
    home.install_from_clone()
    home.uninstall(source=home.clone)
    assert not any(home.ours(path) for path in home.hooks_files.values())
    assert home.ours(home.path / ".claude-work/settings.json") == []


def test_only_the_app_in_this_home_is_stopped(home, tmp_path):
    """Never the same app in someone else's home, or the one you really use."""
    source = tmp_path / "sleep.c"
    source.write_text("#include <unistd.h>\nint main(void) { sleep(120); return 0; }")
    processes = []
    try:
        for folder in (home.path, tmp_path / "other"):
            program = folder / EXECUTABLE
            program.parent.mkdir(parents=True)
            home.run("/usr/bin/clang", source, "-o", program)
            processes.append(subprocess.Popen([str(program)]))
        own, other = processes
        time.sleep(0.5)
        home.command("uv", "exit 1")
        home.install(check=False)
        assert own.poll() is None, "a failed install stops nothing"
        (home.bin / "uv").unlink()

        waiter = threading.Thread(target=own.wait)
        waiter.start()
        home.install()
        waiter.join(10)
        assert own.poll() is not None
        home.uninstall(source=home.data)
        assert other.poll() is None
        assert (tmp_path / "other" / EXECUTABLE).exists()
    finally:
        for process in processes:
            process.kill()
            process.wait()


# --- Putting the previous version back, step by step ---------------------------------------
# An install can stop anywhere between two renames. These run the installer's own `swap` and
# `put_back` on each state the folders can be in, and check that the previous version is what's left.

def installer_part(start, end):
    text = (REPO / "install.sh").read_text()
    begin = text.index(start)
    return text[begin:text.index(end, begin)]


def put_back(tmp_path, data, app, had_app):
    """Run put_back on folders made from `data` and `app`: name -> "old", "new" or missing."""
    root = tmp_path / "share"
    names = {"data": root / "coding-agent-status-bar", "new": root / "work/new",
             "aside": root / "work/previous", "app": tmp_path / "Applications/Status.app",
             "old_app": tmp_path / "Applications/.Status-previous.app"}
    for name, version in {**data, **app}.items():
        names[name].mkdir(parents=True)
        (names[name] / version).touch()
        if version == "new" and name in ("data", "new", "aside"):
            (names[name] / ".new-work").touch()
    functions = tmp_path / "functions.sh"
    functions.write_text(installer_part("swap() {", "finish() {"))
    script = f"""
        set -euo pipefail
        source {functions}
        DATA_DIR={names['data']} NEW={names['new']} ASIDE={names['aside']} MARK=.new-work
        APP={names['app']} OLD_APP={names['old_app']} HAD_APP={int(had_app)} REPLACING=1
        put_back
    """
    subprocess.run(["/bin/bash", "-c", script], check=True, capture_output=True, timeout=30)
    def version(path):
        return {p.name for p in path.iterdir()} - {".new-work"} if path.exists() else set()
    leftovers = [n for n in ("aside", "old_app") if names[n].exists()]
    return version(names["data"]), version(names["app"]), leftovers


@pytest.mark.parametrize("data, expected", [
    ({"data": "old", "new": "new"}, {"old"}),                  # Before the swap
    ({"data": "new", "new": "old"}, {"old"}),                  # After it
    ({"aside": "old", "new": "new"}, {"old"}),                 # Without RENAME_SWAP: set aside
    ({"aside": "old", "data": "new"}, {"old"}),                # ... and the new one moved in
    ({"new": "new"}, set()),                                   # First install, before
    ({"data": "new"}, set()),                                  # ... and after
])
def test_put_back_restores_the_files_from_any_step(tmp_path, data, expected):
    assert put_back(tmp_path, data, {}, had_app=False)[0] == expected


@pytest.mark.parametrize("app, had_app, expected", [
    ({"app": "old"}, True, {"old"}),                           # Not moved yet
    ({"old_app": "old"}, True, {"old"}),                       # Set aside
    ({"old_app": "old", "app": "new"}, True, {"old"}),         # ... and the new one moved in
    ({"app": "new"}, False, set()),                            # First install
    ({}, False, set()),
])
def test_put_back_restores_the_app_from_any_step(tmp_path, app, had_app, expected):
    _, restored, leftovers = put_back(tmp_path, {"data": "old"}, app, had_app)
    assert restored == expected and leftovers == []


@pytest.mark.parametrize("failing", [1, 2, 3])
def test_swap_without_rename_swap_never_loses_the_previous_copy(tmp_path, monkeypatch, failing):
    """On a file system that can't swap, each of the three renames may fail. Whatever is left,
    put_back finds the previous copy."""
    code = installer_part("import ctypes, os, sys", "EOF\n}")
    old, new, aside = tmp_path / "data", tmp_path / "work/new", tmp_path / "work/previous"
    old.mkdir()
    (old / "old").touch()
    new.mkdir(parents=True)
    (new / "new").touch()
    (new / ".new-work").touch()
    fake = type(sys)("ctypes")
    fake.CDLL = lambda _: type("libc", (), {"renamex_np": staticmethod(lambda *a: -1)})
    calls, rename = [], os.rename

    def failing_rename(a, b):
        calls.append(a)
        if len(calls) == failing:
            raise OSError("no")
        rename(a, b)

    monkeypatch.setitem(sys.modules, "ctypes", fake)
    monkeypatch.setattr(os, "rename", failing_rename)
    monkeypatch.setattr(sys, "argv", ["swap", str(new), str(old), str(aside)])
    with pytest.raises(OSError):
        exec(compile(code, "swap", "exec"), {})
    monkeypatch.undo()
    folders = {name: {p.name for p in path.iterdir()} for name, path in
               (("data", old), ("new", new), ("aside", aside)) if path.exists()}
    state = {name: "new" if "new" in names else "old" for name, names in folders.items()}
    assert put_back(tmp_path / "check", state, {}, had_app=False)[0] == {"old"}
