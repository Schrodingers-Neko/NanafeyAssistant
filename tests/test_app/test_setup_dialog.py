"""首次配置向导的真实控件、模型契约和主窗口接入。外部设备、游戏和系统任务均用假对象。"""
from copy import deepcopy
from dataclasses import replace
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import sys

import pytest
import shiboken6
from PySide6.QtCore import QDateTime, QObject, QPoint, QSize, Qt, QThread, QTimer
from PySide6.QtWidgets import QApplication, QPushButton, QSystemTrayIcon, QWidget
from qfluentwidgets import Theme, qconfig, setTheme, setThemeColor
from ruamel.yaml import YAML

from app.common.design_tokens import EVERNIGHT_RED, MARCH7TH_PINK
from app.content import setup_model as setup
from app.content.backend import options
from app.content.notify_model import NotifyModel
from app.setup.dialog import SetupDialog
from module import localization
from module.config import cfg
from module.localization import tr
from module.overview.run_data import Outcome
from module.setup import tasks
from module.setup.run_plan import RunPlan, RunInfo
from tests.test_app.test_language_switch import window

LEFT = Qt.MouseButton.LeftButton


class FakeSetupModel(setup.SetupModel):
    """固定设备、游戏和定时数据，任务名及选项仍取当前语言的实际目录。"""

    def __init__(self, window, mode="local", first=True, windows=True):
        QObject.__init__(self, window)
        self.window = window
        self.config = cfg
        self.mode, self._first, self.windows = mode, first, windows
        self.enabled = tasks.preset_tasks("recommended", self._available())
        self.selected = ("侵蚀隧洞", "睿治之径")
        self._game = self._cloud_before = None
        self._candidates = (setup.GameCandidate("D:/Example/StarRail.exe", "hoyoplay", tr("官方启动器"),
                                                "cn", tr("国服"), False),)
        self.busy = self.block = False
        self.plan = RunPlan("manual", "04:10", "None", False, 4)
        self.calls = []

    def backends(self):
        return tuple(replace(o, available=self.windows) if o.value == "local" else o for o in options())

    def backend(self):
        return self.mode

    def set_backend(self, value):
        if self.block:
            return Outcome(False, tr("请先停止任务，再切换游戏运行位置"))
        self.calls.append(("backend", value))
        self.mode = value
        return Outcome(True)

    def game(self):
        return self._game

    def search_game(self):
        pass

    def searching(self):
        return self.busy

    def set_game(self, path, epic):
        self.calls.append(("game", path, epic))
        self._game = next(item for item in self.candidates() if item.path == path)
        return Outcome(True)

    def set_cloud(self, browser, headless):
        self.calls.append(("cloud", browser, headless))
        return Outcome(True)

    def _available(self):
        return ("power", "daily", "reward", "echo") if self.mode == "adb" else tasks.TASK_IDS

    def tasks(self):
        return tasks.tasks(self._available().__contains__)

    def initial_tasks(self):
        return self.enabled

    enabled_tasks = initial_tasks

    def save_tasks(self, enabled, instance):
        self.calls.append(("tasks", enabled, instance))
        self.enabled, self.selected = enabled, instance
        return Outcome(True)

    def instance(self):
        return self.selected

    def instance_names(self):
        return {**super().instance_names(), "拟造花萼（金）": "回忆之蕾"}

    def account_note(self):
        return ""

    def run_info(self):
        return RunInfo(self.windows, False, 0)

    def run_plan(self):
        return self.plan

    def after_options(self, mode):
        return (("None", tr("无操作")), ("Sleep", tr("睡眠")))

    def after_value(self, mode):
        return self.plan.after if self.plan.mode == mode else "None"

    def save_run_plan(self, plan):
        self.plan = plan
        self.calls.append(("plan", plan))
        return Outcome(True)

    def step_text(self, step):
        return step, "neutral"

    def summary(self):
        return tuple(setup.SummaryRow(key, key, key, "neutral") for key in self.STEPS)

    def finish(self):
        self.calls.append("finish")

    def dismiss(self):
        self.calls.append("dismiss")


@pytest.fixture
def panel(qtbot, isolated_layout, monkeypatch, tmp_path):
    window = QWidget()
    window.resize(1280, 640)
    window.titleBar = QPushButton("title", window)
    window.titleBar.setGeometry(0, 0, 240, 48)
    window.runController = SimpleNamespace(isTaskRunning=lambda: False)
    window.notifyModel = NotifyModel(window)
    qtbot.addWidget(window)
    window.show()
    monkeypatch.setattr("app.setup.dialog.animations_enabled", lambda: False)
    monkeypatch.setattr(cfg, "config", deepcopy(cfg._account_defaults))
    monkeypatch.setattr(cfg, "config_path", str(tmp_path / "config.yaml"))

    def make(mode="local", first=True, windows=True):
        model = FakeSetupModel(window, mode, first, windows)
        dialog = SetupDialog(model, window)
        dialog.open()
        QApplication.processEvents()
        return model, dialog
    return make


def click(qtbot, widget):
    qtbot.mouseClick(widget, LEFT)


@pytest.mark.parametrize("lang", ["zh_CN", "zh_TW", "en_US", "ja_JP", "ko_KR"])
def test_languages_themes_and_sizes(panel, qtbot, compiled_locales, lang, monkeypatch):
    original = localization.get_current_language()
    old_theme, old_color = qconfig.get(qconfig.themeMode), qconfig.get(qconfig.themeColor)
    monkeypatch.setattr(localization, "_locale_dir", str(compiled_locales))
    try:
        localization.load_language(lang)
        _, dialog = panel(first=False)
        if lang == "en_US":
            assert dialog.nextButton.text().isascii()
        for theme, color, size in ((Theme.LIGHT, MARCH7TH_PINK, (1280, 640)), (Theme.DARK, MARCH7TH_PINK, (1680, 960)),
                                   (Theme.DARK, EVERNIGHT_RED, (1280, 640))):
            setTheme(theme)
            setThemeColor(color)
            dialog.parentWidget().resize(*size)
            QApplication.processEvents()
            for i in range(6):
                dialog.goTo(i)
                QApplication.processEvents()
                if lang == "en_US":
                    title = dialog.currentStep().titleLabel
                    assert title.height() >= title.heightForWidth(title.width()), title.text()
                    for button in (dialog.nextButton, dialog.backButton, dialog.runButton, dialog.doneButton):
                        if button.isVisible():
                            assert button.width() >= button.sizeHint().width(), button.text()
        dialog.dismiss()
    finally:
        setTheme(old_theme)
        setThemeColor(old_color)
        localization.load_language(original)
