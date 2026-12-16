"""Read status-only snapshots from the local OpenCode plugin, without API secrets."""

import json
import math
import os
import time

from ..models import Agent, Instance, SessionStatus, State, Tool
from ..paths import config_dir, folder_name
from ..processes import host_app, is_reused

# Snapshot ages to accept, in milliseconds. OpenCode writes one every 2 seconds. One can seem to
# come from the future when the Mac corrects its clock.
MIN_AGE = -5_000
MAX_AGE = 15_000


def timestamp(value: object) -> float:
    """A time the plugin may leave out, or 0 without a usable one."""
    usable = type(value) in (int, float) and math.isfinite(value)  # type: ignore[arg-type]
    return value if usable else 0  # type: ignore[return-value]


def read_bridge_state() -> State:
    """Build the complete menu bar state from live bridge snapshots only."""
    instances = read_bridge_instances()
    return State(instances=instances, connected=bool(instances))


def read_bridge_instances() -> list[Instance]:
    instances: dict[int, Instance] = {}
    seen: set[str] = set()
    now = time.time() * 1000
    for path in sorted((config_dir() / "bridge").glob("*.json")):
        try:
            snapshot = json.loads(path.read_text())
            pid, updated = snapshot["pid"], snapshot["updated"]
            if (
                snapshot["version"] != 1
                or type(pid) is not int
                or pid <= 0
                or type(updated) not in (int, float)
                or not math.isfinite(updated)
                or not MIN_AGE <= now - updated <= MAX_AGE
            ):
                continue
            os.kill(pid, 0)
            if is_reused(pid, updated):
                continue
            host = host_app(pid, updated)
            host_name = host.name if host else ""
            agents = []
            for session in snapshot["sessions"]:
                sid = session["id"]
                directory = session["directory"]
                title = session["title"]
                if not all(isinstance(value, str) for value in (sid, directory, title)):
                    raise ValueError("Invalid session metadata")
                if session["status"] not in ("busy", "retry", "idle"):
                    raise ValueError("Invalid session status")
                if type(session["question"]) is not bool or type(session["permission"]) is not bool:
                    raise ValueError("Invalid attention state")
                if sid in seen:
                    continue
                agents.append(Agent(
                    id=sid,
                    title=title,
                    dir=folder_name(directory) or "global",
                    full_dir=directory,
                    status=SessionStatus.IDLE if session["status"] == "idle" else SessionStatus.BUSY,
                    parent_id=session.get("parentID"),
                    tools=[Tool(name="Approval required", permission_pending=True)]
                    if session["permission"] else [],
                    has_pending_ask_user=session["question"],
                    ask_user_title="OpenCode needs your answer" if session["question"] else "",
                    pid=pid,
                    updated=updated,
                    asked=timestamp(session.get("asked")),
                    finished=timestamp(session.get("finished")),
                    host=host_name,
                ))
            # Negative PIDs identify bridge instances; they are not HTTP ports.
            instance = instances.setdefault(pid, Instance(port=-pid))
            instance.updated, instance.host = updated, host_name
            instance.agents.extend(agents)
            seen.update(agent.id for agent in agents)
        except (OSError, ValueError, KeyError, TypeError):
            # Incomplete, stale or stopped writers must never appear as live sessions.
            continue
    return list(instances.values())
