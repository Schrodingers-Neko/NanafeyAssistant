from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtWidgets import QWidget

from app.content import hna_live


def make(qtbot, monkeypatch, values=None):
    values = {"hnaunlocker_enable": True, "hnaunlocker_risk_accepted": True, **(values or {})}
    monkeypatch.setattr(hna_live, "cfg", SimpleNamespace(get_value=lambda key, default=None: values.get(key, default)))
    window = QWidget()
    qtbot.addWidget(window)
    applier = hna_live.UnlockerLiveApplier(window)
    return applier, values


def test_waits_for_the_last_edit_and_ignores_other_settings(qtbot, monkeypatch):
    applier, values = make(qtbot, monkeypatch)
    applier.apply = Mock()
    applier.timer.timeout.disconnect()
    applier.timer.timeout.connect(applier.apply)
    applier.changed(frozenset({"ui_theme"}))
    assert not applier.timer.isActive()
    applier.changed(frozenset({"hnaunlocker_fps"}))
    applier.changed(frozenset({"hnaunlocker_fps"}))
    qtbot.waitUntil(lambda: applier.apply.called, timeout=3000)
    assert applier.apply.call_count == 1  # Several quick edits, one update.
    values["hnaunlocker_enable"] = False
    applier.changed(frozenset({"hnaunlocker_fov"}))
    assert not applier.timer.isActive()


def test_reports_and_resends_newest_values(qtbot, monkeypatch):
    applier, _ = make(qtbot, monkeypatch)
    sent = []
    monkeypatch.setattr(hna_live.unlocker, "resolve_path", lambda config: "C:/HNAUnlocker.exe")
    monkeypatch.setattr(hna_live.unlocker.UnlockerOptions, "from_config",
                        classmethod(lambda cls, config: cls(90, 0.0, True, True)))
    monkeypatch.setattr(hna_live.QThreadPool, "globalInstance", lambda: SimpleNamespace(start=sent.append))
    shown = []
    monkeypatch.setattr(hna_live.InfoBar, "success", lambda title, *a, **k: shown.append(("success", title)))
    monkeypatch.setattr(hna_live.InfoBar, "warning", lambda title, *a, **k: shown.append(("warning", title)))
    monkeypatch.setattr("app.home_interface.unlocker_summary", lambda config=None: "HNAUnlocker · 90 FPS")

    applier.apply()
    applier.apply()  # A change while the first is in flight is queued, not sent twice at once.
    assert len(sent) == 1 and applier.pending
    applier.finished("applied", 0)
    assert len(sent) == 2 and shown == []  # The newest values went out before anything is reported.
    applier.finished("applied", 0)
    assert shown == [("success", hna_live.tr("已应用到正在运行的游戏"))]
    applier.apply()
    applier.finished("failed", 5)
    assert shown[-1][0] == "warning"
    applier.apply()
    applier.finished("not_running", None)
    assert len(shown) == 2  # Nothing running: the values simply apply at the next launch.


STOPPED = {"format": 1, "app": "HNAUnlocker", "version": "0.4.0", "state": "error", "final": True, "exitCode": 5,
           "error": {"code": "restore-incomplete", "message": "还原尚未完成"}, "message": "还原尚未完成"}


def test_worker_tells_a_game_running_alone_from_nothing_running(tmp_path, monkeypatch):
    import json
    status_file = tmp_path / "status.json"
    status_file.write_text(json.dumps(STOPPED), encoding="utf-8")
    monkeypatch.setattr(hna_live.unlocker, "status_file_path", lambda: str(status_file))
    monkeypatch.setattr(hna_live.unlocker, "apply_live", lambda *a, **k: ("not_running", None))
    results = []

    def run(game_is_running):
        monkeypatch.setattr(hna_live.unlocker, "game_running", lambda: game_is_running)
        task = hna_live._Apply("C:/HNAUnlocker.exe", None)
        task.signals.done.connect(lambda *args: results.append(args))
        task.run()

    run(True)
    run(False)
    assert results == [("game_alone", None, "还原尚未完成"), ("not_running", None, None)]


def test_a_game_running_without_hnaunlocker_is_reported(qtbot, monkeypatch):
    applier, _ = make(qtbot, monkeypatch)
    shown = []
    monkeypatch.setattr(hna_live.InfoBar, "warning", lambda title, content="", **k: shown.append((title, content)))
    applier.finished("game_alone", None, "还原尚未完成")
    assert shown[0][0] == hna_live.tr("HNAUnlocker 没有在运行，新设置无法应用到游戏")
    assert "还原尚未完成" in shown[0][1]


def test_watcher_reports_a_session_that_stopped_while_the_game_runs(qtbot, monkeypatch, tmp_path):
    import json
    import os
    status_file = tmp_path / "status.json"
    status_file.write_text(json.dumps({**STOPPED, "message": "old"}), encoding="utf-8")
    window = QWidget()
    qtbot.addWidget(window)
    shown = []
    monkeypatch.setattr(hna_live.InfoBar, "warning", lambda title, content="", **k: shown.append((title, content)))
    monkeypatch.setattr(hna_live.unlocker, "game_running", lambda: True)
    watcher = hna_live.UnlockerWatcher(window, path=str(status_file), interval=60_000)
    watcher.poll()
    assert shown == []  # Left over from before the window opened.

    def write(status, when):
        status_file.write_text(json.dumps(status), encoding="utf-8")
        os.utime(status_file, ns=(when, when))

    write({**STOPPED, "final": False, "state": "applied", "exitCode": None}, 10 ** 18)
    watcher.poll()
    assert shown == []  # Still running fine.
    write(STOPPED, 2 * 10 ** 18)
    watcher.poll()
    watcher.poll()
    assert len(shown) == 1 and "还原尚未完成" in shown[0][1]  # Reported once.

    monkeypatch.setattr(hna_live.unlocker, "game_running", lambda: False)
    write(STOPPED, 3 * 10 ** 18)
    watcher.poll()
    assert len(shown) == 1  # The game is gone too: nothing to warn about.
