import json
from types import SimpleNamespace

import pytest

from module.hna import attach, process, unlocker


def config(**values):
    values = {"hnaunlocker_enable": True, "hnaunlocker_risk_accepted": True, "hnaunlocker_auto_attach": True, "game_path": "C:/G/NexusAnima.exe",
              **values}
    return SimpleNamespace(get_value=lambda key, default=None: values.get(key, default))


@pytest.fixture
def live(monkeypatch, tmp_path):
    monkeypatch.setattr(attach, "ENABLED", True)
    status_file = tmp_path / "status.json"
    monkeypatch.setattr(unlocker, "status_file_path", lambda: str(status_file))
    return status_file


def procs(*rows):
    return lambda attrs=None: [SimpleNamespace(info={"name": name, "pid": pid, "create_time": created})
                               for name, pid, created in rows]


def test_scan_finds_the_newest_game_and_hnaunlocker():
    scan = process.scan(procs(("NexusAnima.exe", 10, 1.0), ("nexusanima.exe", 11, 2.0), ("HNAUnlocker.exe", 5, 0)))
    assert scan == process.Scan(11, True)
    assert process.scan(procs(("explorer.exe", 1, 0))) == process.Scan(None, False)

    def broken(attrs=None):
        raise OSError("no")
    assert not process.scan(broken).known


def test_auto_attach_only_once_per_game_and_never_after_hnaunlocker_handled_it(live):
    running = process.Scan(42, False)
    assert attach.should_auto_attach(config(), running)
    assert not attach.should_auto_attach(config(), running, attempted={42})
    assert not attach.should_auto_attach(config(), process.Scan(42, True))      # Already attached
    assert not attach.should_auto_attach(config(), process.Scan(None, False))   # No game
    assert not attach.should_auto_attach(config(hnaunlocker_auto_attach=False), running)
    assert not attach.should_auto_attach(config(hnaunlocker_enable=False), running)
    assert not attach.should_auto_attach(config(hnaunlocker_risk_accepted=False), running)  # Not confirmed yet.
    live.write_text(json.dumps({"format": 2, "app": "HNAUnlocker", "gamePid": 42, "final": True, "exitCode": 5}))
    assert not attach.should_auto_attach(config(), running)  # A session already worked on this game.
    assert attach.should_auto_attach(config(), process.Scan(43, False))


def test_attach_starts_hnaunlocker_attached_and_reads_the_outcome(live, monkeypatch):
    monkeypatch.setattr(unlocker, "resolve_path", lambda config: "C:/H/HNAUnlocker.exe")
    monkeypatch.setattr(process, "executable", lambda pid: "D:/Game/NexusAnima.exe")
    commands = []

    class Process:
        def poll(self):
            return None

    def popen(command, **kwargs):
        commands.append(command)
        live.write_text(json.dumps({"format": 2, "app": "HNAUnlocker", "state": "applied", "final": False,
                                    "fps": {"applied": 60}, "fov": {"status": "off"}, "antiFade": {"status": "active",
                                                                                                    "applied": True}}))
        return Process()

    result = attach.attach(config(), 42, popen=popen, version_of=lambda path: (0, 5, 0), sleep=lambda s: None)
    assert result.outcome == "applied" and "60" in result.text
    command = commands[0]
    assert command[1:5] == ["--headless", "--attach", "--game", "D:/Game/NexusAnima.exe"]
    assert "--status-file" in command and "--timeout" in command

    assert attach.attach(config(), 42, popen=popen, version_of=lambda path: (0, 4, 0)).outcome == "unsupported"
    assert attach.attach(config(hnaunlocker_enable=False), 42).outcome == "disabled"
    assert attach.attach(config(hnaunlocker_risk_accepted=False), 42).outcome == "disabled"
    monkeypatch.setattr(unlocker, "resolve_path", lambda config: None)
    assert attach.attach(config(), 42).outcome == "not_installed"


def test_attach_exit_codes_without_a_status_file(live, monkeypatch):
    monkeypatch.setattr(unlocker, "resolve_path", lambda config: "C:/H/HNAUnlocker.exe")
    monkeypatch.setattr(process, "executable", lambda pid: None)

    def exits_with(code):
        return lambda command, **kwargs: SimpleNamespace(poll=lambda: code)

    forwarded = attach.attach(config(), 42, popen=exits_with(0), version_of=lambda path: (0, 5, 0))
    assert forwarded.outcome == "applied"  # Handed to the session that was already attached.
    missing = attach.attach(config(), 42, popen=exits_with(3), version_of=lambda path: (0, 5, 0))
    assert missing.outcome == "failed" and "退出码 3" in missing.text


def test_tests_never_touch_a_real_game():
    # conftest switches these off: no scan of the real process list, no attaching, no ending.
    assert not process.scan().known
    assert process.close_game() == "not_running"
    assert attach.attach(config(), 42).outcome == "disabled"


def test_close_game_asks_first_then_forces(monkeypatch):
    class Game:
        def __init__(self, pid):
            self.pid, self.terminated, self.killed = pid, False, False

        def terminate(self):
            self.terminated = True

        def kill(self):
            self.killed = True

    polite = Game(1)
    assert process.close_game(processes=[polite], post_close=lambda pids: 1,
                              wait_procs=lambda ps, timeout: (ps, [])) == "closed"
    assert not polite.terminated

    stubborn = Game(2)
    calls = []

    def wait_procs(ps, timeout):
        calls.append(timeout)
        return ([], ps) if len(calls) == 1 else (ps, [])

    assert process.close_game(wait=10, processes=[stubborn], post_close=lambda pids: 1, wait_procs=wait_procs) == "ended"
    assert stubborn.terminated and calls[0] == 10
