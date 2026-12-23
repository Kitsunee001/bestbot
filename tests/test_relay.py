"""The GitHub relay (tools/relay.py): which slot is due, which wait comes next, and that it never stacks chains."""
import importlib.util
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def relay(monkeypatch):
    spec = importlib.util.spec_from_file_location("relay_under_test", ROOT / "tools" / "relay.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    return mod


def utc(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


def test_slots_and_waits(relay):
    assert relay.due_slot(utc("2026-12-09T13:04")) is None
    assert relay.due_slot(utc("2026-12-09T13:06")) == (utc("2026-12-09T13:05"), "check")
    assert relay.due_slot(utc("2026-12-09T21:40")) == (utc("2026-12-09T21:30"), "paper")
    assert relay.due_slot(utc("2026-12-12T21:31")) == (utc("2026-12-12T21:30"), "check")      # Saturday summary
    assert relay.next_slot(utc("2026-12-09T13:05:30")) == utc("2026-12-09T13:35")
    assert relay.next_slot(utc("2026-12-09T15:06")) == utc("2026-12-09T15:26")               # the run for 15:30
    assert relay.due_slot(utc("2026-12-09T15:27")) == (utc("2026-12-09T15:26"), "ontime")
    assert relay.due_slot(utc("2026-12-09T15:36")) == (utc("2026-12-09T15:35"), "check")      # its backup
    assert not any(t == "ontime" for _, t in relay.T.slots(utc("2026-12-12T00:00").date()))   # Saturday
    assert relay.next_slot(utc("2026-12-11T21:31")) == utc("2026-12-12T00:25")               # Friday night
    assert relay.wait_env(28.0) == "relay-wait-15" and relay.wait_env(0.4) == "relay-wait-1"
    assert relay.wait_env(1265) == "relay-wait-480" and relay.wait_env(9.6) == "relay-wait-8"


class FakeGh:
    def __init__(self, relay_runs, hosted_runs):
        self.relay_runs, self.hosted_runs, self.calls = relay_runs, hosted_runs, []

    def __call__(self, cmd, **kw):
        args = cmd[1:]
        if args[:2] == ["run", "list"]:
            data = self.relay_runs if "relay.yml" in args else self.hosted_runs
            return subprocess.CompletedProcess(cmd, 0, json.dumps(data), "")
        self.calls.append(" ".join(args[2:3] + args[-2:]))
        return subprocess.CompletedProcess(cmd, 0, "", "")


def run_at(relay, monkeypatch, now, gh, event="workflow_dispatch", test=False):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(relay, "datetime", Frozen)
    monkeypatch.setattr(relay.subprocess, "run", gh)
    monkeypatch.setenv("GITHUB_RUN_ID", "1")
    monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    monkeypatch.setenv("RELAY_TEST", "true" if test else "false")
    return relay.main([])


def test_starts_the_due_slot_and_queues_the_next_hop(relay, monkeypatch):
    gh = FakeGh([{"databaseId": 1, "status": "in_progress", "createdAt": "2026-12-09T13:05:00Z"}],
                [{"databaseId": 9, "status": "completed", "createdAt": "2026-12-09T12:40:00Z"}])
    run_at(relay, monkeypatch, utc("2026-12-09T13:06"), gh)
    assert gh.calls == ["hosted.yml -f trigger=check", "relay.yml -f wait=relay-wait-15"]


def test_skips_a_slot_already_started(relay, monkeypatch):
    gh = FakeGh([], [{"databaseId": 9, "status": "completed", "createdAt": "2026-12-09T13:05:21Z"}])
    run_at(relay, monkeypatch, utc("2026-12-09T13:08"), gh)
    assert gh.calls == ["relay.yml -f wait=relay-wait-15"]


def test_never_stacks_a_second_chain(relay, monkeypatch):
    waiting = [{"databaseId": 2, "status": "waiting", "createdAt": "2026-12-09T12:00:00Z"}]
    gh = FakeGh(waiting, [])
    run_at(relay, monkeypatch, utc("2026-12-09T12:30"), gh)
    assert gh.calls == []                                     # another relay run already waits: no new hop
    gh = FakeGh(waiting, [])
    run_at(relay, monkeypatch, utc("2026-12-09T12:30"), gh, event="schedule")
    assert gh.calls == []                                     # the restart cron does nothing while the chain is alive
    gh = FakeGh([], [])
    run_at(relay, monkeypatch, utc("2026-12-09T12:30"), gh, event="schedule")
    assert gh.calls == ["relay.yml -f wait=relay-wait-30"]    # the chain was broken: the cron restarts it


def test_test_input_starts_a_check(relay, monkeypatch):
    gh = FakeGh([], [])
    run_at(relay, monkeypatch, utc("2026-12-09T11:20"), gh, test=True)
    assert gh.calls[0] == "hosted.yml -f trigger=check" and gh.calls[1].startswith("relay.yml -f wait=relay-wait-")
