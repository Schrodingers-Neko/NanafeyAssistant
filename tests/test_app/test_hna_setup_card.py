from types import SimpleNamespace

import pytest
from PySide6.QtCore import QThread
from PySide6.QtWidgets import QWidget

from app.content import hna_setup
from module.hna import setup


@pytest.fixture(autouse=True)
def risk_confirmed(monkeypatch):
    """HNAUnlocker's risks count as confirmed here; test_hna_master_switch covers the confirmation."""
    from app.tools import risk_consent
    monkeypatch.setattr(risk_consent, "confirm", lambda name, parent, config=None: True)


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


def test_auto_updater_updates_once_waits_for_hnaunlocker_and_blocks_the_card(qtbot, monkeypatch):
    from module.hna import content
    monkeypatch.setattr(content, "NETWORK_ENABLED", True)
    window = QWidget()
    qtbot.addWidget(window)
    updater = hna_setup.UnlockerAutoUpdater(window)
    reasons = ["running", ""]
    monkeypatch.setattr(setup, "auto_update_block", lambda config: reasons[0])
    installs = []

    def install(config, **kwargs):
        installs.append(1)
        assert hna_setup.installing()
        return setup.Status("C:/HNAUnlocker.exe", setup.RELEASE.version)

    monkeypatch.setattr(setup, "install", install)
    shown = []
    monkeypatch.setattr(hna_setup.InfoBar, "success", lambda title, *a, **k: shown.append(title))

    updater.maybe_update()
    assert not installs and not updater.done  # HNAUnlocker is running: try again later.
    reasons.pop(0)
    updater.maybe_update()
    assert updater.busy
    qtbot.waitUntil(lambda: not updater.busy, timeout=5000)
    assert installs == [1] and not hna_setup.installing()
    assert shown == [hna_setup.tr("HNAUnlocker 已自动更新到 {version}").format(version=setup.RELEASE.label)]
    updater.maybe_update()
    assert installs == [1]  # Once per session.


def test_card_waits_while_an_automatic_update_runs(qtbot, monkeypatch):
    monkeypatch.setattr(setup, "status", lambda config: setup.Status(None, None))
    controller = hna_setup.HnaSetupCard(make_host(qtbot))
    monkeypatch.setattr(hna_setup, "_installing", [True])
    controller.refresh()
    assert not controller.card.button.isEnabled()
    assert controller.card.contentLabel.text() == hna_setup.tr("正在自动更新 HNAUnlocker，请稍候")
    monkeypatch.setattr(controller, "confirm", lambda: True)
    controller.start()
    assert controller.task is None  # No second install while one runs.


def test_uninstall_button_shows_only_while_installed(qtbot, monkeypatch):
    states = [setup.Status(None, None)]
    monkeypatch.setattr(setup, "status", lambda config: states[0])
    controller = hna_setup.HnaSetupCard(make_host(qtbot))
    assert controller.uninstallButton.isHidden()
    states[0] = setup.Status("C:/HNAUnlocker.exe", setup.RELEASE.version)
    controller.refresh()
    assert not controller.uninstallButton.isHidden()


def test_uninstall_asks_runs_in_background_and_refreshes_everything(qtbot, monkeypatch):
    states = [setup.Status("C:/HNAUnlocker.exe", setup.RELEASE.version)]
    monkeypatch.setattr(setup, "status", lambda config: states[0])
    worker_threads = []

    def uninstall(**kwargs):
        worker_threads.append(QThread.currentThread())
        assert hna_setup.installing()  # Start Game and attaching wait meanwhile.
        states[0] = setup.Status(None, None)
        return ""

    monkeypatch.setattr(setup, "uninstall", uninstall)
    shown = []
    monkeypatch.setattr(hna_setup.InfoBar, "success", lambda title, *a, **k: shown.append(title))
    host = make_host(qtbot)
    host.refresh_unlocker_options = lambda: shown.append("options")
    controller = hna_setup.HnaSetupCard(host)

    answers = [False]
    monkeypatch.setattr(controller, "confirm_uninstall", lambda: answers.pop(0))
    controller.uninstall()
    assert controller.task is None and not worker_threads  # 取消: nothing happens.

    answers.append(True)
    controller.uninstall()
    assert not controller.card.button.isEnabled() and not controller.uninstallButton.isEnabled()
    qtbot.waitUntil(lambda: controller.task is None, timeout=5000)
    assert worker_threads and worker_threads[0] is not QThread.currentThread()
    assert not hna_setup.installing()
    assert shown == ["options", hna_setup.tr("HNAUnlocker 已卸载")]
    assert controller.uninstallButton.isHidden() and controller.card.button.text() == hna_setup.tr("安装")


def test_uninstall_error_is_shown_and_buttons_come_back(qtbot, monkeypatch):
    monkeypatch.setattr(setup, "status", lambda config: setup.Status("C:/HNAUnlocker.exe", setup.RELEASE.version))

    def fail(**kwargs):
        raise setup.InstallError("still running")

    monkeypatch.setattr(setup, "uninstall", fail)
    errors = []
    monkeypatch.setattr(hna_setup.InfoBar, "error", lambda title, content, **kwargs: errors.append(content))
    controller = hna_setup.HnaSetupCard(make_host(qtbot))
    monkeypatch.setattr(controller, "confirm_uninstall", lambda: True)
    controller.uninstall()
    qtbot.waitUntil(lambda: controller.task is None, timeout=5000)
    assert errors == ["still running"]
    assert controller.card.button.isEnabled() and controller.uninstallButton.isEnabled()
