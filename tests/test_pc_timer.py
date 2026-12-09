"""The PC backup timer (tools/pc_timer.py) starts a hosted run only when GitHub's own schedule hasn't."""
import importlib.util
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

TIMER = Path(__file__).resolve().parents[1] / "tools" / "pc_timer.py"


@pytest.fixture
def timer(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("pc_timer_under_test", TIMER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "HOME", tmp_path)
    monkeypatch.setattr(mod, "STATE", tmp_path / "pc_timer.json")
    monkeypatch.setattr(mod, "LOG", tmp_path / "pc_timer.log")
    return mod


def utc(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


def test_backup_window(timer):
    assert timer.due(utc("2026-12-08T13:14"), set()) is None          # GitHub still has time
    assert timer.due(utc("2026-12-08T13:15"), set()) == (utc("2026-12-08T13:05"), "check")
    assert timer.due(utc("2026-12-08T13:41"), set()) is None          # too late for 13:05, too early for 13:35
    assert timer.due(utc("2026-12-08T21:40"), set()) == (utc("2026-12-08T21:30"), "paper")
    assert timer.due(utc("2026-12-12T13:15"), set()) is None          # Saturday: crypto only
    assert timer.due(utc("2026-12-12T00:35"), set()) == (utc("2026-12-12T00:25"), "check")
    assert timer.due(utc("2026-12-12T21:41"), set()) == (utc("2026-12-12T21:30"), "check")     # weekend summary
    assert timer.due(utc("2026-12-08T13:15"), {utc("2026-12-08T13:05").isoformat()}) is None


class FakeGh:
    """Stands in for subprocess.run when the timer calls gh."""

    def __init__(self, runs, list_ok=True):
        self.runs, self.list_ok, self.started = runs, list_ok, []

    def __call__(self, cmd, **kw):
        if cmd[1:3] == ["run", "list"]:
            if not self.list_ok:
                return subprocess.CompletedProcess(cmd, 1, "", "error connecting to api.github.com")
            return subprocess.CompletedProcess(cmd, 0, json.dumps(self.runs), "")
        if cmd[1:3] == ["workflow", "run"]:
            self.started.append(cmd[-1])
            return subprocess.CompletedProcess(cmd, 0, "Created workflow_dispatch event for hosted.yml at main", "")
        raise AssertionError(f"unexpected command {cmd}")


def run_at(timer, monkeypatch, now, gh):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(timer, "datetime", Frozen)
    monkeypatch.setattr(timer.subprocess, "run", gh)
    return timer.main([])


def test_leaves_the_slot_to_github(timer, monkeypatch):
    gh = FakeGh([{"createdAt": "2026-12-08T13:09:12Z", "event": "schedule"}])
    assert run_at(timer, monkeypatch, utc("2026-12-08T13:15"), gh) == 0
    assert gh.started == []
    assert "GitHub already started it (schedule)" in timer.LOG.read_text()
    assert utc("2026-12-08T13:05").isoformat() in json.loads(timer.STATE.read_text())["done"]
    assert run_at(timer, monkeypatch, utc("2026-12-08T13:20"), gh) == 0      # the slot is handled once
    assert gh.started == [] and timer.LOG.read_text().count("slot ") == 1


def test_starts_the_slot_when_github_missed_it(timer, monkeypatch):
    gh = FakeGh([{"createdAt": "2026-12-08T12:59:58Z", "event": "schedule"}])   # the 12:35 slot's late run
    assert run_at(timer, monkeypatch, utc("2026-12-08T13:15"), gh) == 0
    assert gh.started == ["trigger=check"]
    assert "GitHub hadn't started it; backup started" in timer.LOG.read_text()


def test_starts_the_slot_when_github_cant_be_checked(timer, monkeypatch):
    gh = FakeGh([], list_ok=False)
    assert run_at(timer, monkeypatch, utc("2026-12-08T21:40"), gh) == 0
    assert gh.started == ["trigger=paper"]
    assert "couldn't check GitHub; backup started" in timer.LOG.read_text()
