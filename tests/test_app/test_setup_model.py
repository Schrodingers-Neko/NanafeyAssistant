from dataclasses import replace
import sys
import threading
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QWidget

from app.common.signal_bus import signalBus
from app.content import setup_model as setup
from module.config import cfg
from tests.test_app.test_language_switch import window


@pytest.fixture
def editable(isolated_layout, window, monkeypatch):
    for method in ("set_value", "set_values"):
        monkeypatch.setattr(cfg, method, getattr(type(cfg), method).__get__(cfg))
    monkeypatch.setattr(setup.autostart, "is_enabled", lambda: False)
    monkeypatch.setattr(setup, "read_active_run", lambda: None)
    return window


def test_background_search_ignores_repeat_and_survives_owner_destruction(qtbot, tmp_path, monkeypatch):
    from PySide6.QtCore import QEvent, QCoreApplication, QThreadPool
    from app.content.settings_state import config_events
    path = tmp_path / "StarRail.exe"
    path.touch()
    release = threading.Event()
    ids = []
    def search(_):
        ids.append(threading.get_ident())
        release.wait(3)
        return [setup.game_search.Found(str(path), "hoyoplay")]
    monkeypatch.setattr(setup.game_search, "search_games", search)
    window = QWidget()
    window.runController = Mock()
    window.accountModel = SimpleNamespace(bindingChanged=config_events(cfg).reloaded)
    window.notifyModel = SimpleNamespace(changed=config_events(cfg).reloaded)
    model = setup.SetupModel(window)
    with qtbot.waitSignal(model.searchFinished):
        model.search_game()
        model.search_game()
        assert model.searching()
        release.set()
    assert ids == [ids[0]] and ids[0] != threading.get_ident()
    assert not model.searching() and model.candidates()[0].source_text == "官方启动器"
    release.clear()
    model.search_game()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    release.set()
    assert QThreadPool.globalInstance().waitForDone(3000)


def test_main_window_startup_actions_and_settings_search(editable, qtbot, monkeypatch):
    from app import main_window as main
    window = editable
    model = window.setupModel
    events = []
    monkeypatch.setattr(main, "checkUpdate", lambda owner, flag: events.append(("update", flag)))
    monkeypatch.setattr(main, "checkAnnouncement", lambda owner: events.append("announcement"))
    monkeypatch.setattr(window, "startFullTask", lambda: events.append("run"))
    monkeypatch.setattr(main.InfoBar, "info", Mock())
    monkeypatch.setattr(main.InfoBar, "warning", Mock())
    class Dialog(QWidget):
        closed = Signal(bool)
        runRequested = Signal()
        linkRequested = Signal(str)
        def __init__(self, model, parent):
            super().__init__(parent)
            self.model = model
        def open(self):
            self.show()
        def done_step(self, complete):
            self.model.finish() if complete else self.model.dismiss()
            self.close()
            self.closed.emit(complete)
    module = ModuleType("app.setup.dialog")
    module.SetupDialog = Dialog
    monkeypatch.setitem(sys.modules, module.__name__, module)
    cfg.set_value("setup_wizard_pending", True)
    window.start_minimized_to_tray = False
    monkeypatch.setattr(window.runController, "isTaskRunning", lambda: False)
    for task, tray, twin, readonly, paused in [
        ("main", False, False, False, False), (None, True, False, False, False),
        (None, False, True, False, False), (None, False, False, True, False), (None, False, False, False, True)]:
        with monkeypatch.context() as patch:
            patch.setattr(window, "startup_task", task)
            patch.setattr(window, "start_minimized_to_tray", tray)
            patch.setattr(setup, "in_desktop_twin", lambda: twin)
            patch.setattr(cfg, "_readonly", readonly)
            patch.setattr(cfg, "writes_suspended", paused)
            assert not window._shouldOpenSetup() and model.pending(cfg)
            if twin or readonly or paused:
                assert not window.openSetup()
    with monkeypatch.context() as patch:
        patch.setattr(window.runController, "isTaskRunning", lambda: True)
        assert not window._shouldOpenSetup() and model.pending(cfg)
    assert window._shouldOpenSetup(), (window.startup_task, window.start_minimized_to_tray,
                                       model.pending(cfg), model.blocked_reason())
    window._finishStartup()
    assert window._setup_dialog is None and not events
    qtbot.waitUntil(lambda: window._setup_dialog is not None)
    dialog = window._setup_dialog
    assert not dialog.isWindow() and model.first_time()
    assert window.openSetup() and window._setup_dialog is dialog and not events
    monkeypatch.setattr(window.runController, "isTaskRunning", lambda: True)
    dialog.done_step(False)
    qtbot.waitUntil(lambda: events == [("update", True), "announcement"])
    assert not model.pending(cfg) and "设置 › 高级" in main.InfoBar.info.call_args.args[1]
    assert main.InfoBar.info.call_args.kwargs["duration"] == 6000
    assert window.navigate("setting:setup_wizard")
    page = window.settingInterface.pages["advanced"]
    assert page.host.sections[0].cards[0] is page.host.setupWizardCard
    for word in ("向导", "新手", "引导", "初始化", "首次设置", "重新配置"):
        assert window.searchIndex.query(word, settings_only=True)[0].link == "setting:setup_wizard"
    page.host.setupWizardCard.button.click()
    dialog = window._setup_dialog
    assert not model.first_time()
    dialog.runRequested.emit()
    assert "run" not in events
    dialog.done_step(True)
    qtbot.waitUntil(lambda: "run" in events)
    assert window.openSetup()
    dialog = window._setup_dialog
    navigate = Mock()
    monkeypatch.setattr(window, "navigate", navigate)
    dialog.done_step(True)
    dialog.linkRequested.emit("setting:game_path")
    qtbot.waitUntil(lambda: navigate.called)
    navigate.assert_called_once_with("setting:game_path")


def test_constructor_and_search_failures_reach_existing_logger(editable, qtbot, monkeypatch):
    from app import main_window as main
    from module.logger import log
    error = Mock()
    monkeypatch.setattr(log, "error", error)
    info = Mock()
    monkeypatch.setattr(main.InfoBar, "error", info)
    monkeypatch.setattr("app.setup.dialog.SetupDialog", Mock(side_effect=ValueError("bad panel")))
    assert not editable.openSetup() and editable._setup_dialog is None
    assert "ValueError" in error.call_args.args[0] and "bad panel" in info.call_args.args[1]
    monkeypatch.setattr(setup.game_search, "search_games", Mock(side_effect=OSError("missing source")))
    model = editable.setupModel
    with qtbot.waitSignal(model.searchFinished, timeout=3000):
        model.search_game()
    assert not model.searching() and not model.candidates()
    assert "OSError" in error.call_args.args[0]


def test_reopening_uses_new_configured_game_even_if_old_search_is_still_running(editable, qtbot, monkeypatch):
    model = editable.setupModel
    old_entered, release_old = threading.Event(), threading.Event()
    monkeypatch.setitem(cfg.config, "game_path", "first/StarRail.exe")
    def search(path):
        if path.startswith("first"):
            old_entered.set()
            release_old.wait(5)
        return [setup.game_search.Found(path, "configured")]
    monkeypatch.setattr(setup.game_search, "search_games", search)
    model.search_game()
    try:
        qtbot.waitUntil(old_entered.is_set)
        monkeypatch.setitem(cfg.config, "game_path", "second/StarRail.exe")
        model.begin(False)
        with qtbot.waitSignal(model.searchFinished):
            model.search_game()
    finally:
        release_old.set()
    from PySide6.QtCore import QThreadPool
    assert QThreadPool.globalInstance().waitForDone(3000)
    qtbot.wait(20)
    assert [item.path for item in model.candidates()] == ["second/StarRail.exe"]
    model.begin(False)
    assert not model.candidates()


def test_summary_uses_saved_action_for_each_mode(editable, monkeypatch):
    model = editable.setupModel
    cfg.set_values({"scheduled_tasks": [], "after_finish": "None", "autostart_gui_task": ""})
    assert model.summary()[3].text == "我自己点开始"
    assert model.after_value("daily") == "None"
    monkeypatch.setattr(setup.autostart, "is_supported", lambda: True)
    monkeypatch.setattr(setup.autostart, "is_enabled", lambda: True)
    cfg.set_values({"autostart_gui_task": "main", "autostart_open_gui": True, "after_finish": "Sleep"})
    model.begin(False)
    assert model.summary()[3].text == "登录 Windows 后自动运行，完成后睡眠"
    cfg.set_value("scheduled_tasks", [{"program": "self", "args": "main", "time": "22:00", "post_action": "None"}])
    assert model.summary()[3].text == "每天 22:00 自动运行"
