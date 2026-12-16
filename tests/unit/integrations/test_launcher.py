"""Tests for the native launcher, compiled against a stand-in for Python so nothing starts."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[3] / "integrations" / "launcher.m"
MAX_LOG = 1024 * 1024
# Just enough of Python's C API: "running" Python prints the code and the config folder.
PYTHON_H = """
#include <stdio.h>
#include <stdlib.h>
typedef struct { int use_environment, parse_argv; void *program_name, *executable; } PyConfig;
typedef int PyStatus;
static void PyConfig_InitPythonConfig(PyConfig *c) {}
static PyStatus PyConfig_SetBytesString(PyConfig *c, void *field, const char *s) { return 0; }
static PyStatus Py_InitializeFromConfig(PyConfig *c) { return 0; }
static void PyConfig_Clear(PyConfig *c) {}
static int PyStatus_Exception(PyStatus s) { return 0; }
static void Py_ExitStatusException(PyStatus s) {}
static void Py_FinalizeEx(void) {}
static int PyRun_SimpleString(const char *code) {
    const char *config = getenv("XDG_CONFIG_HOME");
    printf("XDG_CONFIG_HOME=%s\\n", config ? config : "");
    fprintf(stderr, "started\\n");
    return 0;
}
"""

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or shutil.which("clang") is None, reason="needs macOS and clang"
)


def build(folder, *defines):
    (folder / "Python.h").write_text(PYTHON_H)
    program = folder / "launcher"
    subprocess.run(
        ["clang", str(SOURCE), "-o", str(program), "-framework", "Foundation", f"-I{folder}",
         '-DPYTHON_EXECUTABLE="python"', *defines],
        check=True, capture_output=True, timeout=60,
    )
    return program


def launch(program, home, **env):
    # macOS finds the home folder from the user account, unless CFFIXED_USER_HOME is set.
    result = subprocess.run(
        [str(program)], capture_output=True, text=True, timeout=30,
        env={**os.environ, "HOME": str(home), "CFFIXED_USER_HOME": str(home), **env},
    )
    assert result.returncode == 0
    return result.stdout.strip()


def test_log_is_capped_keeping_the_last_one(tmp_path):
    program = build(tmp_path)
    logs = tmp_path / "Library/Logs/CodingAgentStatusBar"
    launch(program, tmp_path)
    launch(program, tmp_path)
    assert (logs / "launcher.log").read_text() == "started\n" * 2

    for letter in "ab":
        (logs / "launcher.log").write_text(letter * (MAX_LOG + 1))
        launch(program, tmp_path)
        assert (logs / "launcher.log").read_text() == "started\n"
        assert (logs / "launcher.log.1").read_text()[:1] == letter
    assert len(list(logs.iterdir())) == 2


def test_config_folder_from_installing_reaches_the_app(tmp_path):
    """The Dock and Finder start the app without your shell's variables."""
    program = build(tmp_path, '-DSTATUS_BAR_CONFIG_HOME="/my config"')
    assert launch(program, tmp_path) == "XDG_CONFIG_HOME=/my config"
    assert launch(program, tmp_path, XDG_CONFIG_HOME="/other") == "XDG_CONFIG_HOME=/my config"
    assert launch(build(tmp_path), tmp_path) == "XDG_CONFIG_HOME="
