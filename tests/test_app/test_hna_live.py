from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtWidgets import QWidget

from app.content import hna_live


def make(qtbot, monkeypatch, values=None):
    values = {"hnaunlocker_enable": True, **(values or {})}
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
