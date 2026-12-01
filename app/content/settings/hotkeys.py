import os

from PySide6.QtWidgets import QFileDialog
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets import PushSettingCard

from app.card.pushsettingcard1 import PushSettingCardKey
from app.card.switchsettingcard1 import SwitchSettingCard1
from app.content.keys import build_keys
from module.config import cfg
from module.hna import screenshot
from module.localization import tr


class ScreenshotFolderCard(PushSettingCard):
    """Where the screenshot hotkey saves pictures: Pictures\\Nanafey Assistant, or a folder of your choosing."""

    def __init__(self, parent=None):
        super().__init__(tr("选择…"), FIF.FOLDER, tr("截图保存位置"), "", parent)
        self.clicked.connect(self.choose)
        self._show()

    def _show(self):
        chosen = cfg.get_value(screenshot.FOLDER_KEY) or ""
        self.setContent(chosen or tr("{folder}（默认）").format(folder=screenshot.default_folder()))

    def choose(self):
        folder = QFileDialog.getExistingDirectory(self.window(), tr("选择截图保存位置"), screenshot.folder(cfg))
        if folder:
            cfg.set_value(screenshot.FOLDER_KEY, os.path.normpath(folder))
            self._show()


def _reload_hotkey(host):
    service = getattr(host.window, "screenshotHotkey", None)
    if service is not None:
        service.reload()


def build(host):
    build_keys(host, "hotkeys")
    host.screenshotHotkeyEnableCard = SwitchSettingCard1(
        FIF.CAMERA, tr("截图快捷键"),
        tr("游戏运行时按下按键，在后台截取游戏画面并保存，可在「工具箱 → 截图库」查看"),
        "screenshot_hotkey_enable", parent=host.card_parent)
    host.screenshotHotkeyEnableCard.switchButton.checkedChanged.connect(lambda _on: _reload_hotkey(host))
    host.hotkey_screenshotCard = PushSettingCardKey(tr("按住以修改"), FIF.CAMERA, tr("截图按键"), "hotkey_screenshot",
                                                    parent=host.card_parent)
    host.hotkey_screenshotCard.keyChanged.connect(lambda: _reload_hotkey(host))
    host.screenshotFolderCard = ScreenshotFolderCard(host.card_parent)
    return host.finish("hotkeys")
