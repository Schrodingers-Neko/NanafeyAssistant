from datetime import datetime
from pathlib import Path
from unittest.mock import Mock

from PySide6.QtCore import QObject, Signal
from ruamel.yaml import YAML

from app.common.signal_bus import signalBus
from app.overview_model import OverviewModel
from app.navigation import navigate
from module.navigation import parse_link
from module.overview.samples import _Config
from utils import runs


class Page(QObject):
    taskStarted = Signal()
    taskFinished = Signal(int)
    pauseStateChanged = Signal()


def test_run_navigation(monkeypatch, tmp_path):
    from PySide6.QtGui import QDesktopServices
    monkeypatch.setattr(runs, "runs_dir", lambda: str(tmp_path))
    window = Mock()
    monkeypatch.setattr("app.navigation.highlight", Mock())
    assert navigate(window, "run:current")
    window.switchTo.assert_called_once_with(window.logInterface)
    assert navigate(window, "run:schedule")
    window.logInterface.showSchedule.assert_called_once()
    for link in ("run:../test", "run:current#file", "run:fake.json"):
        assert parse_link(link) is None
    run_id = "20261123-130000-abcd"
    warning = Mock()
    monkeypatch.setattr("qfluentwidgets.InfoBar.warning", warning)
    window.logInterface.showRun.return_value = False
    assert not navigate(window, "run:" + run_id)
    warning.assert_called_once()
    window.logInterface.showRun.return_value = True
    assert navigate(window, "run:" + run_id)
    window.logInterface.showRun.assert_called_with(run_id)


def test_appearance_controls_offscreen(qtbot, monkeypatch, tmp_path):
    from app.setting_interface import SettingInterface
    from app.content.settings.appearance import cfg, QFileDialog
    from module.overview.cards import background_path
    example = YAML(typ="safe").load(Path("assets/config/config.example.yaml"))
    monkeypatch.setattr(cfg, "config", example)
    monkeypatch.setattr(cfg, "config_path", str(tmp_path / "config.yaml"))
    cfg.set_values({"banner_path": "./assets/app/images/bg37.jpg", "overview_show_mascot": True})
    page = SettingInterface()
    qtbot.addWidget(page)
    assert background_path(cfg) == ""
    chosen = str(tmp_path / "背景.png")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (chosen, "Images"))
    page.pages["appearance"].host.overviewBackgroundCard.leftClicked.emit()
    assert cfg.banner_path == background_path(cfg) == chosen
    page.pages["appearance"].host.overviewBackgroundCard.rightClicked.emit()
    assert cfg.banner_path == ""
    page.pages["appearance"].host.overviewMascotCard.switchButton.setChecked(False)
    assert cfg.overview_show_mascot is False
