# coding:utf-8
"""桌面快捷方式设置卡片与创建对话框（设置 → 高级 → 启动与权限，Windows）。

可以创建三种快捷方式：打开小助手、启动游戏、运行某个任务（见 utils/shortcuts.py）。
运行任务时，「设置 → 任务结束后」的操作同样生效，对话框会提示；关闭小助手可以单独勾选。
"""
from typing import Union

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CheckBox,
    ComboBox,
    FluentIconBase,
    InfoBar,
    InfoBarPosition,
    LineEdit,
    MessageBox,
    MessageBoxBase,
    PushSettingCard,
    SubtitleLabel,
)

from app.tools.connection import display_connection
from module.config import cfg
from module.localization import tr
from module.logger import log
from module.search.setting_text import CHOICES
from utils import shortcuts
from utils.tasks import supported_tasks


class DesktopShortcutDialog(MessageBoxBase):
    """选择快捷方式打开什么、起什么名字，然后在桌面创建。"""

    def __init__(self, parent=None, folder=None):
        super().__init__(parent)
        self.folder = folder  # 测试用；默认是当前用户的桌面
        self.created = None  # 创建成功后的 .lnk 路径
        self._nameEdited = False
        self.titleLabel = SubtitleLabel(tr("创建桌面快捷方式"), self.widget)

        self.kindLabel = BodyLabel(tr("打开快捷方式时："), self.widget)
        self.kindCombo = ComboBox(self.widget)
        self.kindCombo.addItem(tr("打开小助手"), userData=shortcuts.LAUNCHER)
        self.kindCombo.addItem(tr("启动游戏"), userData=shortcuts.GAME)
        self.kindCombo.addItem(tr("运行任务"), userData=shortcuts.TASK)

        self.taskLabel = BodyLabel(tr("要运行的任务："), self.widget)
        self.taskCombo = ComboBox(self.widget)
        for task_id, name in shortcuts.shortcut_tasks(supported_tasks(display_connection(cfg))).items():
            self.taskCombo.addItem(tr(name), userData=task_id)
        self.exitCheck = CheckBox(tr("任务完成后关闭小助手"), self.widget)
        self.afterRunLabel = CaptionLabel("", self.widget)
        self.afterRunLabel.setWordWrap(True)

        self.nameLabel = BodyLabel(tr("名称："), self.widget)
        self.nameEdit = LineEdit(self.widget)
        self.nameEdit.setClearButtonEnabled(True)
        self.noteLabel = CaptionLabel(
            tr("快捷方式会放在桌面上。小助手需要管理员权限，每次打开快捷方式时 Windows 都会询问一次。"), self.widget)
        self.noteLabel.setWordWrap(True)
        self.errorLabel = BodyLabel("", self.widget)
        self.errorLabel.setStyleSheet("color: #e74c3c;")
        self.errorLabel.setWordWrap(True)
        self.errorLabel.setVisible(False)

        for widget in (self.titleLabel, self.kindLabel, self.kindCombo, self.taskLabel, self.taskCombo,
                       self.exitCheck, self.afterRunLabel, self.nameLabel, self.nameEdit, self.noteLabel,
                       self.errorLabel):
            self.viewLayout.addWidget(widget)
        self.viewLayout.setSpacing(8)
        self.widget.setMinimumWidth(440)
        self.yesButton.setText(tr("创建"))
        self.cancelButton.setText(tr("取消"))

        self.kindCombo.currentIndexChanged.connect(self._choiceChanged)
        self.taskCombo.currentIndexChanged.connect(self._choiceChanged)
        self.nameEdit.textEdited.connect(self._onNameEdited)
        self._choiceChanged()

    # The choice ------------------------------------------------------------------------------------

    @property
    def kind(self):
        return self.kindCombo.currentData()

    @property
    def task(self):
        return self.taskCombo.currentData() if self.kind == shortcuts.TASK else None

    def shortcut(self):
        return shortcuts.for_current_app(self.kind, task=self.task, exit_after=self.exitCheck.isChecked(),
                                         name=self.nameEdit.text())

    def _onNameEdited(self, text):
        self._nameEdited = bool(text.strip())

    def _choiceChanged(self, *_):
        running_task = self.kind == shortcuts.TASK
        for widget in (self.taskLabel, self.taskCombo, self.exitCheck):
            widget.setVisible(running_task)
        action = cfg.get_value("after_finish", "None")
        self.afterRunLabel.setVisible(running_task and action not in (None, "", "None"))
        if self.afterRunLabel.isVisibleTo(self):
            self.afterRunLabel.setText(
                tr("任务结束后还会按「设置 → 任务结束后」执行：{action}").format(
                    action=tr(CHOICES["after_finish"].get(action, action))))
        if not self._nameEdited and (not running_task or self.task):
            self.nameEdit.setText(shortcuts.default_name(self.kind, self.task))
        self.errorLabel.setVisible(False)
        self.yesButton.setEnabled(not running_task or self.task is not None)

    # Creating --------------------------------------------------------------------------------------

    def _confirmReplace(self, name):
        box = MessageBox(tr("替换已有的快捷方式？"),
                         tr("桌面上已经有「{name}」，替换后它会改为打开这里选择的内容。").format(name=name), self.window())
        box.yesButton.setText(tr("替换"))
        box.cancelButton.setText(tr("取消"))
        return bool(box.exec())

    def validate(self) -> bool:
        shortcut = self.shortcut()
        folder = self.folder or shortcuts.desktop_dir()
        replace = shortcuts.path_in(folder, shortcut).exists()
        if replace and not self._confirmReplace(shortcut.name):
            return False
        try:
            self.created = shortcuts.write(shortcut, folder, replace=replace)
        except Exception as error:  # COM 错误不是 OSError，一并说明后留在对话框里
            log.warning(f"创建桌面快捷方式失败：{error}")
            self.errorLabel.setText(tr("没有创建快捷方式：{reason}").format(reason=error))
            self.errorLabel.setVisible(True)
            return False
        log.info(f"已创建桌面快捷方式：{self.created}（{shortcut.command_line or '无参数'}）")
        return True


class DesktopShortcutSettingCard(PushSettingCard):
    """「创建」按钮打开 DesktopShortcutDialog，成功后提示快捷方式的名称。"""

    def __init__(self, icon: Union[str, QIcon, FluentIconBase], title, content=None, parent=None):
        super().__init__(tr("创建"), icon, title, content, parent)
        self.clicked.connect(self.openDialog)

    def openDialog(self):
        dialog = DesktopShortcutDialog(self.window())
        if dialog.exec() and dialog.created is not None:
            InfoBar.success(
                title=tr("已创建桌面快捷方式"),
                content=tr("桌面上的「{name}」").format(name=dialog.created.stem),
                orient=Qt.Orientation.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=3000,
                parent=self.window(),
            )
