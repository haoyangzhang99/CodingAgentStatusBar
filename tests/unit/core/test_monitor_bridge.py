import json
import os
import time
from pathlib import Path

import pytest

from coding_agent_status_bar.core.models import SessionStatus
from coding_agent_status_bar.core.monitor import bridge
from coding_agent_status_bar.core.processes import Host


@pytest.fixture
def snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    path = tmp_path / ".config/coding-agent-status-bar/bridge/status.json"
    path.parent.mkdir(parents=True)
    data = {
        "version": 1,
        "pid": os.getpid(),
        "updated": time.time() * 1000,
        "directory": "/project",
        "sessions": [{
            "id": "ses_test", "title": "Test session", "directory": "/project",
            "status": "busy", "tools": [], "question": False, "permission": False,
        }],
    }
    path.write_text(json.dumps(data))
    monkeypatch.setattr(bridge, "is_reused", lambda pid, recorded: False)
    monkeypatch.setattr(bridge, "host_app", lambda pid, recorded: Host("OpenCode", "/OpenCode.app"))
    return path, data


def test_sessions_and_processes_know_their_host(snapshot):
    _, data = snapshot
    [instance] = bridge.read_bridge_instances()
    [agent] = instance.agents
    for item in (instance, agent):
        assert (item.pid, item.updated, item.host) == (os.getpid(), data["updated"], "OpenCode")


def test_another_process_with_the_same_id_is_ignored(snapshot, monkeypatch):
    monkeypatch.setattr(bridge, "is_reused", lambda pid, recorded: True)
    assert bridge.read_bridge_instances() == []


@pytest.mark.parametrize("sent,read", [
    ({}, (0, 0)), ({"asked": 5, "finished": 6}, (5, 6)),
    ({"asked": "5", "finished": True}, (0, 0)), ({"asked": float("nan")}, (0, 0)),
])
def test_times_are_optional(snapshot, sent, read):
    """A plugin loaded before an update doesn't send them."""
    path, data = snapshot
    data["sessions"][0].update(sent)
    path.write_text(json.dumps(data))
    [agent] = bridge.read_bridge_instances()[0].agents
    assert (agent.asked, agent.finished) == read


@pytest.mark.parametrize("status", ["busy", "retry", "idle"])
def test_bridge_status_and_native_attention(snapshot, status):
    path, data = snapshot
    data["sessions"][0].update(status=status, question=True, permission=True)
    path.write_text(json.dumps(data))
    instances = bridge.read_bridge_instances()
    assert len(instances) == 1
    assert instances[0].port == -os.getpid()
    agent = instances[0].agents[0]
    assert agent.status == (SessionStatus.IDLE if status == "idle" else SessionStatus.BUSY)
    assert agent.has_pending_ask_user
    assert agent.tools[0].may_need_permission


@pytest.mark.parametrize("change", [
    {"updated": 0}, {"updated": float("inf")}, {"pid": -1}, {"pid": "bad"},
    {"version": 2}, {"sessions": None}, {"sessions": [{}]},
])
def test_invalid_or_stale_snapshot_is_ignored(snapshot, change):
    path, data = snapshot
    data.update(change)
    path.write_text(json.dumps(data))
    assert bridge.read_bridge_instances() == []


@pytest.mark.parametrize("age,live", [
    (-6_000, False), (-4_000, True), (0, True), (14_000, True), (16_000, False),
])
def test_snapshot_age_allows_for_a_small_clock_change(snapshot, monkeypatch, age, live):
    path, data = snapshot
    monkeypatch.setattr(bridge.time, "time", lambda: 2_000_000)
    data["updated"] = 2_000_000_000 - age
    path.write_text(json.dumps(data))
    assert bool(bridge.read_bridge_instances()) is live


@pytest.mark.parametrize("updated", [float("nan"), float("inf"), float("-inf"), "1", True, None])
def test_snapshot_time_must_be_a_finite_number(snapshot, monkeypatch, updated):
    path, data = snapshot
    monkeypatch.setattr(bridge.time, "time", lambda: 0.001)
    data["updated"] = updated
    path.write_text(json.dumps(data))
    assert bridge.read_bridge_instances() == []


@pytest.mark.parametrize("directory,name", [
    ("/work/project/", "project"), ("/work/project//", "project"), ("/", "global"), ("", "global"),
])
def test_folder_name_ignores_trailing_slashes(snapshot, directory, name):
    path, data = snapshot
    data["sessions"][0]["directory"] = directory
    path.write_text(json.dumps(data))
    [agent] = bridge.read_bridge_instances()[0].agents
    assert (agent.dir, agent.full_dir) == (name, directory)


def test_snapshots_are_read_from_xdg_config_home(snapshot, tmp_path, monkeypatch):
    path, _ = snapshot
    moved = tmp_path / "xdg/coding-agent-status-bar/bridge/status.json"
    moved.parent.mkdir(parents=True)
    path.rename(moved)
    assert bridge.read_bridge_instances() == []
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert len(bridge.read_bridge_instances()) == 1


def test_dead_process_is_ignored(snapshot, monkeypatch):
    def dead(*args):
        raise ProcessLookupError
    monkeypatch.setattr(bridge.os, "kill", dead)
    assert bridge.read_bridge_instances() == []


def test_snapshots_group_by_process_and_deduplicate(snapshot):
    path, data = snapshot
    path.with_name("duplicate.json").write_text(json.dumps(data))
    data["sessions"][0]["id"] = "ses_second"
    path.with_name("second.json").write_text(json.dumps(data))
    instances = bridge.read_bridge_instances()
    assert len(instances) == 1
    assert {a.id for a in instances[0].agents} == {"ses_test", "ses_second"}


def test_malformed_file_does_not_hide_valid_snapshot(snapshot):
    path, _ = snapshot
    path.with_name("broken.json").write_text("{")
    assert len(bridge.read_bridge_instances()) == 1


def test_bridge_state_connected_only_with_live_snapshots(snapshot):
    path, _ = snapshot
    state = bridge.read_bridge_state()
    assert state.connected and state.busy_count == 1
    path.unlink()
    empty = bridge.read_bridge_state()
    assert not empty.connected and empty.instances == []
