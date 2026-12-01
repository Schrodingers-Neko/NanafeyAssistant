"""Settings → 游戏与启动 → 随游戏启动: the programs that start with the game (module.hna.companions)."""
import os

from PySide6.QtCore import QFileInfo, Qt, Signal
from PySide6.QtWidgets import QFileDialog, QFileIconProvider, QHBoxLayout, QLabel, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, CaptionLabel, CheckBox, ExpandGroupSettingCard, FluentIcon, PushButton,
                            SwitchButton, TransparentToolButton)

from app.pages.common import secondary
from module.config import cfg
from module.hna import companions
from module.localization import tr

ERROR_COLOR = "#c42b1c"


class CompanionRow(QWidget):
    changed = Signal()
    removed = Signal()

    def __init__(self, companion, parent=None):
        super().__init__(parent)
        self.companion = companion
        self.iconLabel = QLabel(self)
        self.iconLabel.setFixedSize(24, 24)
        icon = QFileIconProvider().icon(QFileInfo(companion.path))
        self.iconLabel.setPixmap(icon.pixmap(24, 24))
        self.nameLabel = BodyLabel(companion.name, self)
        self.pathLabel = secondary(CaptionLabel(companion.path, self))
        if not os.path.isfile(companion.path):
            self.pathLabel.setText(tr("找不到这个文件：{path}").format(path=companion.path))
            self.pathLabel.setStyleSheet(f"color: {ERROR_COLOR};")
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(self.nameLabel)
        texts.addWidget(self.pathLabel)
        self.closeBox = CheckBox(tr("随游戏关闭"), self)
        self.closeBox.setChecked(companion.close_with_game)
        self.closeBox.setVisible(companion.closable)
        self.closeBox.setToolTip(tr("游戏退出时关闭这个程序（只关闭由助手启动的那一个）"))
        self.closeBox.stateChanged.connect(lambda _state: self.changed.emit())
        self.switch = SwitchButton(self)
        self.switch.setOnText(tr("开"))
        self.switch.setOffText(tr("关"))
        self.switch.setChecked(companion.enabled)
        self.switch.checkedChanged.connect(lambda _on: self.changed.emit())
        self.removeButton = TransparentToolButton(FluentIcon.DELETE, self)
        self.removeButton.setToolTip(tr("移除"))
        self.removeButton.clicked.connect(self.removed)
        row = QHBoxLayout(self)
        row.setContentsMargins(48, 10, 16, 10)
        row.setSpacing(12)
        row.addWidget(self.iconLabel, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addLayout(texts, 1)
        row.addWidget(self.closeBox)
        row.addWidget(self.switch)
        row.addWidget(self.removeButton)

    def value(self):
        return companions.Companion(self.companion.path, self.switch.isChecked(),
                                    self.closeBox.isChecked() and self.companion.closable, self.companion.args)


class CompanionsCard(ExpandGroupSettingCard):
    def __init__(self, parent=None):
        super().__init__(FluentIcon.APPLICATION, tr("随游戏启动的程序"), "", parent)
        self.addButton = PushButton(FluentIcon.ADD, tr("添加程序…"), self)
        self.addButton.clicked.connect(self.choose)
        self.addWidget(self.addButton)
        self.rows = []
        self.render()

    def render(self):
        for widget in list(self.widgets):
            self.removeGroupWidget(widget)
            widget.hide()
            widget.deleteLater()
        self.rows = []
        items = companions.load(cfg)
        for companion in items:
            row = CompanionRow(companion)
            row.changed.connect(self._save)
            row.removed.connect(lambda r=row: self._remove(r))
            self.addGroupWidget(row)
            self.rows.append(row)
        if not items:
            hint = secondary(CaptionLabel(tr("还没有添加程序。添加后，游戏启动时会自动打开它们，例如录屏、语音或帧率工具")))
            hint.setWordWrap(True)
            hint.setContentsMargins(48, 12, 16, 12)
            self.addGroupWidget(hint)
        enabled = sum(1 for item in items if item.enabled)
        self.card.setContent(tr("游戏启动时自动打开，已添加 {count} 个，开启 {enabled} 个").format(count=len(items), enabled=enabled)
                        if items else tr("游戏启动时自动打开你常用的程序"))
        self.addButton.setEnabled(len(items) < companions.MAX_PROGRAMS)

    def _save(self):
        companions.save(cfg, [row.value() for row in self.rows])
        items = companions.load(cfg)
        enabled = sum(1 for item in items if item.enabled)
        self.card.setContent(tr("游戏启动时自动打开，已添加 {count} 个，开启 {enabled} 个").format(count=len(items), enabled=enabled))

    def _remove(self, row):
        companions.save(cfg, [r.value() for r in self.rows if r is not row])
        self.render()

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self.window(), tr("选择随游戏启动的程序"), "",
                                              tr("程序或快捷方式 (*.exe *.lnk *.bat *.cmd *.url)"))
        if not path:
            return
        path = os.path.normpath(path)
        items = list(companions.load(cfg))
        if any(os.path.normcase(item.path) == os.path.normcase(path) for item in items):
            return
        items.append(companions.Companion(path))
        companions.save(cfg, items)
        self.render()
        self.setExpand(True)
