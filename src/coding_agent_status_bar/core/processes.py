"""Finds the app hosting a session, such as the terminal or editor it runs in, by walking from
the session's process up through its parents."""

import ctypes
import struct
from dataclasses import dataclass
from typing import Optional

# sysctl({CTL_KERN, KERN_PROC, KERN_PROC_PID, pid}) fills in a struct kinfo_proc. Unlike libproc,
# it also describes other users' processes, such as the root-owned `login` between Terminal and
# your shell. Its layout is fixed on 64-bit macOS: p_starttime is at 0 and e_ppid at 560.
KERN_PROC_PID = (1, 14, 1)
KINFO_SIZE = 648
START_OFFSET = 0
PARENT_OFFSET = 560
# Real process trees are far shallower; this only stops a walk that can't end.
MAX_DEPTH = 64
# How much later than its status file a process may seem to have started, in milliseconds. The
# Mac can correct its clock in between.
CLOCK_SLACK = 5_000


# int sysctl(int *name, u_int namelen, void *oldp, size_t *oldlenp, void *newp, size_t newlen).
# Without argtypes, ctypes would pass the last argument as a 32-bit int, not a size_t.
_libc = ctypes.CDLL(None, use_errno=True)
_sysctl = _libc.sysctl
_sysctl.argtypes = [
    ctypes.POINTER(ctypes.c_int), ctypes.c_uint, ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p, ctypes.c_size_t,
]
_sysctl.restype = ctypes.c_int


@dataclass(frozen=True)
class Process:
    parent: int
    started: float  # Milliseconds since 1970


@dataclass(frozen=True)
class Host:
    """A running app with a Dock icon."""

    name: str
    path: str


def process_info(pid: int) -> Optional[Process]:
    """A process's parent and start time, or None if it has exited."""
    name = (ctypes.c_int * 4)(*KERN_PROC_PID, pid)
    buffer = ctypes.create_string_buffer(KINFO_SIZE)
    size = ctypes.c_size_t(KINFO_SIZE)
    # For an unknown process it succeeds without filling anything in.
    if _sysctl(name, 4, buffer, ctypes.byref(size), None, 0) != 0 or size.value != KINFO_SIZE:
        return None
    seconds, microseconds = struct.unpack_from("<qi", buffer, START_OFFSET)
    [parent] = struct.unpack_from("<i", buffer, PARENT_OFFSET)
    return Process(parent=parent, started=seconds * 1000 + microseconds / 1000)


def is_reused(pid: int, recorded: float) -> bool:
    """Whether this process started after its ID was recorded (in milliseconds), so it's another
    one that got the same ID."""
    process = process_info(pid)
    return process is not None and process.started > recorded + CLOCK_SLACK


def regular_app(pid: int) -> Optional[Host]:
    """The app this process is, if it's one with a Dock icon rather than a helper."""
    import AppKit

    app = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    if app is None or app.activationPolicy() != AppKit.NSApplicationActivationPolicyRegular:
        return None
    name, url = app.localizedName(), app.bundleURL()
    return Host(name=str(name), path=str(url.path())) if name and url is not None else None


def host_app(pid: int, recorded: float) -> Optional[Host]:
    """The app that a session's process runs in, or None, such as under tmux or ssh, whose
    servers no app started. `recorded` is when the process ID was written down."""
    if is_reused(pid, recorded):
        return None
    for _ in range(MAX_DEPTH):
        process = process_info(pid)
        # 1 is launchd, which starts every app, so there's nothing above it.
        if process is None or pid <= 1:
            return None
        host = regular_app(pid)
        if host is not None:
            return host
        pid = process.parent
    return None
