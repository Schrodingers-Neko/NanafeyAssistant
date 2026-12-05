# coding:utf-8
"""快捷方式设置卡片与创建对话框（设置 → 高级 → 启动与权限，Windows）。

可以在桌面和/或开始菜单创建四种快捷方式：打开小助手、启动游戏、运行某个任务、运行某个流程
（见 utils/shortcuts.py）。运行任务或流程时，「设置 → 任务结束后」的操作同样生效，对话框会提示；
关闭小助手可以单独勾选。流程编排页和助手总览也能打开这个对话框（create_shortcut）。
开启「免 UAC 运行」后打开快捷方式不再弹出 UAC（见 utils/uac_free.py），对话框会说明。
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
from utils import shortcuts, uac_free
from utils.tasks import supported_tasks

DESKTOP = "desktop"
START_MENU = "start_menu"


def _uac_note():
    """快捷方式打开时会不会弹出 UAC（快捷方式经 Nanafey Shortcut.exe 启动，开关免 UAC 运行后已有的快捷方式也跟着变）。"""
    try:
        skip = uac_free.shortcuts_skip_uac()
    except Exception:
        skip = False
    if skip:
        return tr("已开启「免 UAC 运行」，打开快捷方式时不会再询问管理员权限。")
    return tr("小助手需要管理员权限，每次打开快捷方式时 Windows 都会询问一次。"
              "开启「设置 → 高级 → 免 UAC 运行」后不再询问，已经创建的快捷方式也一样。")


def _workflow_names():
    try:
        from module.workflow import list_workflow_names
        return list_workflow_names()
    except Exception as error:  # 流程文件损坏时，其余快捷方式照常可用
        log.warning(f"读取流程列表失败：{error}")
        return []


class DesktopShortcutDialog(MessageBoxBase):
    """选择快捷方式打开什么、放在哪里、起什么名字，然后创建。"""

    def __init__(self, parent=None, folders=None, kind=None, task=None, workflow=None):
        super().__init__(parent)
        # 测试用；默认是当前用户的桌面和开始菜单（第一次用到时才查找）
        self._folders = dict(folders or {})
        self.created = []  # 创建成功的 .lnk 路径
        self._nameEdited = False
        self.titleLabel = SubtitleLabel(tr("创建快捷方式"), self.widget)

        self.kindLabel = BodyLabel(tr("打开快捷方式时："), self.widget)
        self.kindCombo = ComboBox(self.widget)
        self.kindCombo.addItem(tr("打开小助手"), userData=shortcuts.LAUNCHER)
        self.kindCombo.addItem(tr("启动游戏"), userData=shortcuts.GAME)
        self.kindCombo.addItem(tr("运行任务"), userData=shortcuts.TASK)
        self.kindCombo.addItem(tr("运行流程"), userData=shortcuts.WORKFLOW)

        self.taskLabel = BodyLabel(tr("要运行的任务："), self.widget)
        self.taskCombo = ComboBox(self.widget)
        for task_id, name in shortcuts.shortcut_tasks(supported_tasks(display_connection(cfg))).items():
            self.taskCombo.addItem(tr(name), userData=task_id)
        self.workflowLabel = BodyLabel(tr("要运行的流程："), self.widget)
        self.workflowCombo = ComboBox(self.widget)
        for name in _workflow_names():
            self.workflowCombo.addItem(name, userData=name)
        self.noWorkflowLabel = CaptionLabel(tr("还没有流程，请先在「流程编排」中新建"), self.widget)
        self.exitCheck = CheckBox(tr("完成后关闭小助手"), self.widget)
        self.afterRunLabel = CaptionLabel("", self.widget)
        self.afterRunLabel.setWordWrap(True)

        self.nameLabel = BodyLabel(tr("名称："), self.widget)
        self.nameEdit = LineEdit(self.widget)
        self.nameEdit.setClearButtonEnabled(True)
        self.placeLabel = BodyLabel(tr("放在："), self.widget)
        self.desktopCheck = CheckBox(tr("桌面"), self.widget)
        self.desktopCheck.setChecked(True)
        self.startMenuCheck = CheckBox(tr("开始菜单"), self.widget)
        self.noteLabel = CaptionLabel(_uac_note(), self.widget)
        self.noteLabel.setWordWrap(True)
        self.errorLabel = BodyLabel("", self.widget)
        self.errorLabel.setStyleSheet("color: #e74c3c;")
        self.errorLabel.setWordWrap(True)
        self.errorLabel.setVisible(False)

        for widget in (self.titleLabel, self.kindLabel, self.kindCombo, self.taskLabel, self.taskCombo,
                       self.workflowLabel, self.workflowCombo, self.noWorkflowLabel, self.exitCheck,
                       self.afterRunLabel, self.nameLabel, self.nameEdit, self.placeLabel, self.desktopCheck,
                       self.startMenuCheck, self.noteLabel, self.errorLabel):
            self.viewLayout.addWidget(widget)
        self.viewLayout.setSpacing(8)
        self.widget.setMinimumWidth(440)
        self.yesButton.setText(tr("创建"))
        self.cancelButton.setText(tr("取消"))

        self._preset(kind, task, workflow)
        self.kindCombo.currentIndexChanged.connect(self._choiceChanged)
        self.taskCombo.currentIndexChanged.connect(self._choiceChanged)
        self.workflowCombo.currentIndexChanged.connect(self._choiceChanged)
        self.desktopCheck.stateChanged.connect(self._choiceChanged)
        self.startMenuCheck.stateChanged.connect(self._choiceChanged)
        self.nameEdit.textEdited.connect(self._onNameEdited)
        self._choiceChanged()

    def _preset(self, kind, task, workflow):
        for combo, value in ((self.kindCombo, kind), (self.taskCombo, task), (self.workflowCombo, workflow)):
            index = combo.findData(value) if value else -1
            if index >= 0:
                combo.setCurrentIndex(index)

    # The choice ------------------------------------------------------------------------------------

    @property
    def kind(self):
        return self.kindCombo.currentData()

    @property
    def task(self):
        return self.taskCombo.currentData() if self.kind == shortcuts.TASK else None

    @property
    def workflow(self):
        return self.workflowCombo.currentData() if self.kind == shortcuts.WORKFLOW else None

    def places(self):
        return [place for place, check in ((DESKTOP, self.desktopCheck), (START_MENU, self.startMenuCheck))
                if check.isChecked()]

    def folder(self, place):
        if place not in self._folders:
            self._folders[place] = shortcuts.desktop_dir() if place == DESKTOP else shortcuts.start_menu_dir()
        return self._folders[place]

    def shortcut(self):
        return shortcuts.for_current_app(self.kind, task=self.task, workflow=self.workflow,
                                         exit_after=self.exitCheck.isChecked(), name=self.nameEdit.text())

    def _onNameEdited(self, text):
        self._nameEdited = bool(text.strip())

    def _ready(self):
        if self.kind == shortcuts.TASK:
            return self.task is not None
        if self.kind == shortcuts.WORKFLOW:
            return self.workflow is not None
        return True

    def _choiceChanged(self, *_):
        running_task = self.kind == shortcuts.TASK
        running_workflow = self.kind == shortcuts.WORKFLOW
        for widget in (self.taskLabel, self.taskCombo):
            widget.setVisible(running_task)
        for widget in (self.workflowLabel, self.workflowCombo):
            widget.setVisible(running_workflow)
        self.noWorkflowLabel.setVisible(running_workflow and self.workflowCombo.count() == 0)
        self.exitCheck.setVisible(running_task or running_workflow)
        action = cfg.get_value("after_finish", "None")
        self.afterRunLabel.setVisible((running_task or running_workflow) and action not in (None, "", "None"))
        if self.afterRunLabel.isVisibleTo(self):
            self.afterRunLabel.setText(
                tr("任务结束后还会按「设置 → 任务结束后」执行：{action}").format(
                    action=tr(CHOICES["after_finish"].get(action, action))))
        if not self._nameEdited and self._ready():
            self.nameEdit.setText(shortcuts.default_name(self.kind, self.task, self.workflow))
        self.errorLabel.setVisible(False)
        self.yesButton.setEnabled(self._ready() and bool(self.places()))

    # Creating --------------------------------------------------------------------------------------

    def _confirmReplace(self, name):
        box = MessageBox(tr("替换已有的快捷方式？"),
                         tr("已经有名为「{name}」的快捷方式，替换后它会改为打开这里选择的内容。").format(name=name),
                         self.window())
        box.yesButton.setText(tr("替换"))
        box.cancelButton.setText(tr("取消"))
        return bool(box.exec())

    def _fail(self, error):
        log.warning(f"创建快捷方式失败：{error}")
        self.errorLabel.setText(tr("没有创建快捷方式：{reason}").format(reason=error))
        self.errorLabel.setVisible(True)
        return False

    def validate(self) -> bool:
        try:
            shortcut = self.shortcut()
            targets = [(place, shortcuts.path_in(self.folder(place), shortcut)) for place in self.places()]
        except Exception as error:  # 流程名等无效时留在对话框里说明
            return self._fail(error)
        if any(path.exists() for _, path in targets) and not self._confirmReplace(shortcut.name):
            return False
        self.created = []
        for place, path in targets:
            try:
                self.created.append(shortcuts.write(shortcut, self.folder(place), replace=path.exists()))
            except Exception as error:  # COM 错误不是 OSError，一并说明后留在对话框里
                return self._fail(error)
        log.info(f"已创建快捷方式：{', '.join(map(str, self.created))}（{shortcut.command_line or '无参数'}）")
        return True


def create_shortcut(window, kind=None, task=None, workflow=None):
    """打开创建对话框（可预先选好类型、任务或流程），成功后提示快捷方式的名称和位置。返回创建的路径。"""
    dialog = DesktopShortcutDialog(window, kind=kind, task=task, workflow=workflow)
    if not dialog.exec() or not dialog.created:
        return []
    places = [tr("桌面") if place == DESKTOP else tr("开始菜单") for place in dialog.places()]
    InfoBar.success(
        title=tr("已创建快捷方式"),
        content=tr("「{name}」已放在：{places}").format(name=dialog.created[0].stem, places=tr("、").join(places)),
        orient=Qt.Orientation.Horizontal,
        isClosable=True,
        position=InfoBarPosition.TOP,
        duration=3000,
        parent=window,
    )
    return dialog.created


class DesktopShortcutSettingCard(PushSettingCard):
    """「创建」按钮打开 DesktopShortcutDialog，成功后提示快捷方式的名称。"""

    def __init__(self, icon: Union[str, QIcon, FluentIconBase], title, content=None, parent=None):
        super().__init__(tr("创建"), icon, title, content, parent)
        self.clicked.connect(self.openDialog)

    def openDialog(self):
        create_shortcut(self.window())
