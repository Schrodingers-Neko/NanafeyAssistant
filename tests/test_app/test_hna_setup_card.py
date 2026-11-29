from types import SimpleNamespace

from PySide6.QtCore import QThread
from PySide6.QtWidgets import QWidget

from app.content import hna_setup
from module.hna import setup


def make_host(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    return SimpleNamespace(card_parent=parent, window=parent)


def test_card_describes_each_state():
    assert hna_setup.describe(setup.Status(None, None))[1] == hna_setup.tr("安装")
    assert hna_setup.describe(setup.Status("C:/x.exe", (0, 2, 0)))[1] == hna_setup.tr("更新")
    text, button = hna_setup.describe(setup.Status("C:/x.exe", setup.RELEASE.version))
    assert "C:/x.exe" in text and button == hna_setup.tr("重新安装")


def test_install_runs_in_background_and_reports_on_gui_thread(qtbot, monkeypatch):
    monkeypatch.setattr(setup, "status", lambda config: setup.Status(None, None))
    worker_threads = []

    def install(config, **kwargs):
        worker_threads.append(QThread.currentThread())
        kwargs["progress"](10, 20)
        return setup.Status("C:/HNAUnlocker.exe", setup.RELEASE.version)

    monkeypatch.setattr(setup, "install", install)
    controller = hna_setup.HnaSetupCard(make_host(qtbot))
    monkeypatch.setattr(controller, "confirm", lambda: True)
    gui_thread = QThread.currentThread()
    seen = []
    original = controller.finished

    def finished(result, error):
        seen.append((QThread.currentThread(), result, error))
        original(result, error)

    monkeypatch.setattr(controller, "finished", finished)

    controller.start()
    assert not controller.card.button.isEnabled()  # No second install while one runs.
    qtbot.waitUntil(lambda: controller.task is None, timeout=5000)

    assert worker_threads and worker_threads[0] is not gui_thread
    assert seen[0][0] is gui_thread and seen[0][2] == ""
    assert controller.card.button.isEnabled()


def test_install_error_is_shown_and_button_comes_back(qtbot, monkeypatch):
    monkeypatch.setattr(setup, "status", lambda config: setup.Status(None, None))

    def fail(config, **kwargs):
        raise setup.InstallError("boom")

    monkeypatch.setattr(setup, "install", fail)
    errors = []
    monkeypatch.setattr(hna_setup.InfoBar, "error", lambda title, content, **kwargs: errors.append(content))
    controller = hna_setup.HnaSetupCard(make_host(qtbot))
    monkeypatch.setattr(controller, "confirm", lambda: True)

    controller.start()
    qtbot.waitUntil(lambda: controller.task is None, timeout=5000)

    assert errors == ["boom"]
    assert controller.card.button.isEnabled()
