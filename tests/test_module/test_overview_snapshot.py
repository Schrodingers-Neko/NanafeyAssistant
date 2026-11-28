from dataclasses import replace
from datetime import datetime, timedelta
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from ruamel.yaml import YAML

from module.navigation import parse_link
from module.task_catalog import step_page
from module.overview import cards, history, readings
from module.overview.samples import sample_snapshot, _Config
from module.overview.snapshot import build_snapshot, make_greeting, time_greeting
from module.overview.types import LiveRun, PowerReading
from module.settings_registry import Scope, find_setting
from utils import runs


@pytest.mark.parametrize("status,before,after", [("failed", "failed", "ready"), ("stopped", "stopped", "ready"),
                                                ("success", "ready", "ready")])
def test_refresh_priority_and_later_success(status, before, after):
    sample = sample_snapshot("ready")
    now = datetime(2026, 11, 24, 3, 59, 59)
    last = replace(sample.last_run, ended_at=now, status=status)
    hist = history.History(last)
    def state(at, live=None, setup=None, records=hist):
        return make_greeting(at, live, setup, records, sample.plan, sample.daily).state
    assert state(now) == before and state(now + timedelta(seconds=1)) == after
    setup = sample_snapshot("setup").checks[0]
    assert state(now, setup=setup) == "setup"
    assert state(now, LiveRun("power", "清体力"), setup) == "running"
    assert state(now, records=history.History(replace(last, status="success"))) == "ready"


@pytest.mark.parametrize("hour,prefix", [(4, "晚上"), (5, "早上"), (10, "早上"), (11, "中午"), (13, "中午"),
                                         (14, "下午"), (17, "下午"), (18, "晚上"), (23, "晚上")])
def test_greeting_hours(hour, prefix):
    assert time_greeting(hour).startswith(prefix)


@pytest.mark.parametrize("value,minutes,expected,left", [
    (186, 0, 186, 360), (186, 5.5, 186, 30), (186, 6, 187, 360), (186, 17, 188, 60), (186, -10, 186, 360),
    (299, 5, 299, 60), (299, 6, 300, None), (0, 3 * 24 * 60, 300, None), (300, 1, 300, None), (302, 60, 302, None),
])
def test_power_recovers_every_six_minutes_up_to_the_cap(value, minutes, expected, left):
    read_at = datetime(2026, 11, 23, 8)
    reading = PowerReading(value, read_at, read_at + timedelta(seconds=readings.seconds_until_full(value)))
    now = read_at + timedelta(minutes=minutes)
    assert (readings.power_now(reading, now), readings.next_power_in(reading, now)) == (expected, left)


@pytest.mark.parametrize("backend,saved,shown,hidden", [
    ("local", None, 2, False), ("nonsense", None, 0, True),
    ("local", [{"id": "game"}], 1, False),
    ("nonsense", [], 0, False), ("nonsense", [{"id": "menu", "name": "空菜单", "menu": []}], 0, False),
])
def test_shortcuts_hidden_by_the_connection_are_not_reported_as_missing(backend, saved, shown, hidden):
    cfg = _Config(**YAML(typ="safe").load(Path("assets/config/config.example.yaml")))
    cfg.control_backend, cfg.overview_shortcuts = backend, saved
    snapshot = build_snapshot(cfg, now=datetime(2026, 11, 23, 13), is_file=lambda _: False,
                              connection=("local", False, None), history_reader=lambda _: history.History())
    assert (len(snapshot.shortcuts), snapshot.shortcuts_hidden, snapshot.unavailable) == (shown, hidden, ())


def test_recording_does_not_change_action_result(monkeypatch):
    session = runs.RunSession({"run_id": "20261123-100000-abcd"})
    monkeypatch.setattr(runs, "_current_session", session)
    monkeypatch.setattr(session, "_save", lambda: None)
    assert runs.observe_step("daily", lambda: False)() is False
    assert session.record["steps"][0]["status"] == "failed"
    with pytest.raises(ValueError):
        runs.observe_step("power", Mock(side_effect=ValueError("read")))()
    assert session.record["steps"][-1]["status"] == "failed"
    monkeypatch.setattr(session, "update_record", Mock(side_effect=OSError))
    assert runs.observe_step("daily", lambda: 123)() == 123


@pytest.mark.parametrize("backend", ["local"])
def test_login_check_only_with_observed_evidence_for_this_backend_and_game_day(backend):
    sample = sample_snapshot("failed")
    cfg = _Config(**YAML(typ="safe").load(Path("assets/config/config.example.yaml")))
    def login_checks(last, backend):
        return [c for c in cards.checks(cfg, sample.now, None, backend, last, None) if c.id == "login"]
    last = replace(sample.last_run, login_required=backend)
    check, = login_checks(last, backend)
    assert find_setting(parse_link(check.link)[1])
    assert not login_checks(last, "adb")
    assert not login_checks(replace(last, login_required=None), backend)
    assert not login_checks(replace(last, status="success"), backend)
    assert not login_checks(replace(last, ended_at=sample.now - timedelta(days=1)), backend)


def test_history_orders_by_finish_and_marks_all_corrupt(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "runs_dir", lambda: str(tmp_path))
    now = datetime(2026, 11, 23, 12)
    def save(run_id, data):
        (tmp_path / (run_id + ".json")).write_text(json.dumps(data), encoding="utf-8")
    save("20261123-095900-abcd", {"status": "success"})
    assert history.read_history(now).unreadable
    save("20261123-100000-abcd", {"task":"main", "started_at":"2026-11-23T10:00:00",
                                  "ended_at":"2026-11-23T11:40:00", "status":"success"})
    save("20261123-110000-abcd", {"task":"power", "started_at":"2026-11-23T11:00:00",
                                  "ended_at":"2026-11-23T11:01:00", "status":"failed"})
    hist = history.read_history(now)
    assert not hist.unreadable and hist.last == hist.full and hist.last.task == "main"
