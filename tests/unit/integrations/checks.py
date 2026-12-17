"""Checks shared by the hook script tests."""

import importlib.util
import json
import os
import stat
import subprocess

import pytest


def commands(value):
    """Every hook command in a hooks file, whatever its shape."""
    if isinstance(value, dict):
        own = [value["command"]] if isinstance(value.get("command"), str) else []
        return own + [c for v in value.values() for c in commands(v)]
    if isinstance(value, list):
        return [c for v in value for c in commands(v)]
    return []


def check_xdg_config_home(home, run, folder, event, payload, hooks_file):
    """Status files follow XDG_CONFIG_HOME, and the installed hooks remember it, since an app
    started from the Dock doesn't have your shell's variables."""
    xdg = home / "my config"
    (xdg / "coding-agent-status-bar").mkdir(parents=True)
    (xdg / "coding-agent-status-bar/no-autolaunch").touch()
    moved = xdg / "coding-agent-status-bar" / folder
    default = home / ".config/coding-agent-status-bar" / folder

    run(home, event, payload=payload, env={"XDG_CONFIG_HOME": str(xdg)})
    [status] = moved.iterdir()
    assert not default.exists()
    status.unlink()

    # The XDG rules say to ignore a relative path.
    run(home, event, payload=payload, env={"XDG_CONFIG_HOME": "relative"})
    assert len(list(default.iterdir())) == 1

    run(home, "install")
    assert "XDG_CONFIG_HOME" not in hooks_file.read_text()
    run(home, "install", env={"XDG_CONFIG_HOME": str(xdg)})
    installed = commands(json.loads(hooks_file.read_text()))
    assert installed and all(c.startswith("XDG_CONFIG_HOME='") for c in installed)
    command = next(c for c in installed if f" {event} ||" in c)
    environment = {k: v for k, v in os.environ.items() if k != "CURSOR_VERSION"}
    subprocess.run(["/bin/sh", "-c", command], input=json.dumps(payload), text=True, check=True,
                   capture_output=True, env={**environment, "HOME": str(home)}, timeout=30)
    assert len(list(moved.iterdir())) == 1

    run(home, "uninstall")
    assert not commands(json.loads(hooks_file.read_text()))


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


class PrivateFiles:
    """The file the hooks go in can hold secrets, such as API keys in Claude Code's settings, so
    no copy of it may be easier to read than it is. Each hook script's tests subclass this."""

    SCRIPT = None
    HOOKS_FILE = ""
    # Our backup's name, and for the older scripts, its name before the app was renamed.
    BACKUPS = (".bak-coding-agent-status-bar",)

    @pytest.fixture
    def hooks_file(self, home):
        path = home / self.HOOKS_FILE
        path.write_text('{"hooks": {}}')
        return path

    def run(self, home, command):
        raise NotImplementedError

    def backup(self, hooks_file, suffix=BACKUPS[0]):
        return hooks_file.with_name(hooks_file.name + suffix)

    @pytest.mark.parametrize("original", [0o600, 0o640, 0o644])
    def test_backup_keeps_the_mode_of_the_original(self, home, hooks_file, original):
        hooks_file.chmod(original)
        assert self.run(home, "install").returncode == 0
        assert mode(hooks_file) == original
        assert mode(self.backup(hooks_file)) == original

    def test_files_are_private_from_the_start(self, home, hooks_file, monkeypatch):
        """Not written with the default mode and then changed: here, changing it does nothing."""
        hooks_file.chmod(0o600)
        monkeypatch.setenv("HOME", str(home))
        spec = importlib.util.spec_from_file_location("hook_script", self.SCRIPT)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        monkeypatch.setattr(os, "chmod", lambda *args, **kwargs: None)
        monkeypatch.setattr(os, "fchmod", lambda *args: None)
        before = os.umask(0)
        try:
            assert module.install() == 0
        finally:
            os.umask(before)
        assert mode(hooks_file) == 0o600
        assert mode(self.backup(hooks_file)) == 0o600

    def test_new_file_is_private(self, home, hooks_file):
        hooks_file.unlink()
        assert self.run(home, "install").returncode == 0
        assert mode(hooks_file) == 0o600

    @pytest.mark.parametrize("command", ["install", "uninstall"])
    @pytest.mark.parametrize("up_to_date", [True, False])
    def test_tightens_a_backup_from_an_earlier_version(self, home, hooks_file, command, up_to_date):
        if up_to_date:
            self.run(home, "install")
        hooks_file.chmod(0o600)
        for suffix in self.BACKUPS:
            self.backup(hooks_file, suffix).write_text("old")
            self.backup(hooks_file, suffix).chmod(0o644)
        assert self.run(home, command).returncode == 0
        left = [b for b in (self.backup(hooks_file, s) for s in self.BACKUPS) if b.exists()]
        assert left and all(mode(b) == 0o600 and b.read_text() == "old" for b in left)

    def test_never_opens_up_a_backup(self, home, hooks_file):
        hooks_file.chmod(0o644)
        self.backup(hooks_file).write_text("old")
        self.backup(hooks_file).chmod(0o600)
        self.run(home, "install")
        assert mode(self.backup(hooks_file)) == 0o600

    def test_leaves_no_temporary_file(self, home, hooks_file):
        self.run(home, "install")
        self.run(home, "uninstall")
        assert {p.name for p in hooks_file.parent.iterdir()} == {
            hooks_file.name, self.backup(hooks_file).name,
        }

    def test_writes_through_a_symbolic_link(self, home, hooks_file, tmp_path):
        """Such as a file kept in a dotfiles folder: the link stays, and the file it points to
        changes."""
        dotfiles = tmp_path / "dotfiles"
        dotfiles.mkdir()
        real = dotfiles / hooks_file.name
        hooks_file.rename(real)
        hooks_file.symlink_to(real)
        assert self.run(home, "install").returncode == 0
        assert hooks_file.is_symlink() and commands(json.loads(real.read_text()))
        assert self.run(home, "uninstall").returncode == 0
        assert hooks_file.is_symlink() and not commands(json.loads(real.read_text()))
        assert [p.name for p in dotfiles.iterdir()] == [real.name]

    @pytest.mark.parametrize("command", ["install", "uninstall"])
    def test_a_file_that_cannot_be_read_is_reported(self, home, hooks_file, command):
        hooks_file.unlink()
        hooks_file.mkdir()
        result = self.run(home, command)
        assert result.returncode == 1 and "Traceback" not in result.stderr
        assert "Could not read" in result.stderr and "left it unchanged" in result.stderr

    @pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
    def test_a_file_that_cannot_be_written_is_reported(self, home, hooks_file):
        original = hooks_file.read_text()
        hooks_file.parent.chmod(0o500)
        try:
            result = self.run(home, "install")
        finally:
            hooks_file.parent.chmod(0o700)
        assert result.returncode == 1 and "Traceback" not in result.stderr
        assert "Could not write" in result.stderr and "left it unchanged" in result.stderr
        assert hooks_file.read_text() == original
