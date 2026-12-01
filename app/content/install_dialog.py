"""Choose where to install the game (PLAN.md, M4 step 8).

Says what the chosen folder is before anything is downloaded: new or empty (install there), an install
Nanafey started (continue it), a folder that already has the game (just use it), or a folder with other
files (refused: the install would mix with them).
"""
import os
import shutil

from PySide6.QtWidgets import QFileDialog, QHBoxLayout
from qfluentwidgets import BodyLabel, CaptionLabel, FluentIcon, LineEdit, MessageBoxBase, PushButton, SubtitleLabel

from app.pages.common import secondary, style_primary
from module.hna import GAME_EXE, game_files
from module.localization import tr

# The CN beta's build (0.75.0): 17.14 GB installed. Shown as a guide; the install checks the real size.
GAME_SIZE_HINT = 17.2 * 1024 ** 3
ERROR_COLOR = "#c42b1c"


def _free_text(folder):
    probe = folder
    while probe and not os.path.exists(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    try:
        free = shutil.disk_usage(probe).free
    except OSError:
        return "", None
    return tr("该磁盘可用 {size}").format(size=f"{free / 1024 ** 3:.1f} GB"), free


class InstallDialog(MessageBoxBase):
    def __init__(self, parent, folder=""):
        super().__init__(parent)
        self.titleLabel = SubtitleLabel(tr("安装游戏"), self.widget)
        self.textLabel = secondary(BodyLabel(
            tr("从官方服务器下载《崩坏：因缘精灵》到下面的文件夹，大约需要 {size}。可以随时暂停，下次从中断处继续。"
               "如果已经装过游戏，也可以直接选择它所在的文件夹。").format(size="17 GB"), self.widget))
        self.textLabel.setWordWrap(True)
        self.pathEdit = LineEdit(self.widget)
        self.pathEdit.setText(folder or game_files.default_install_folder())
        self.pathEdit.textChanged.connect(self._describe)
        self.browseButton = PushButton(FluentIcon.FOLDER, tr("选择…"), self.widget)
        self.browseButton.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.pathEdit, 1)
        row.addWidget(self.browseButton)
        self.stateLabel = CaptionLabel(self.widget)
        self.stateLabel.setWordWrap(True)
        self.viewLayout.addWidget(self.titleLabel)
        self.viewLayout.addWidget(self.textLabel)
        self.viewLayout.addLayout(row)
        self.viewLayout.addWidget(self.stateLabel)
        self.widget.setMinimumWidth(520)
        style_primary(self.yesButton)
        self.cancelButton.setText(tr("取消"))
        self.state = ""
        self._describe()

    def folder(self):
        text = self.pathEdit.text().strip().strip('"')
        return os.path.normpath(text) if text else ""

    def _browse(self):
        start = self.folder()
        while start and not os.path.isdir(start):
            parent = os.path.dirname(start)
            start = "" if parent == start else parent
        chosen = QFileDialog.getExistingDirectory(self, tr("选择安装位置"), start)
        if chosen:
            chosen = os.path.normpath(chosen)
            # A non-empty folder that isn't a game: install into a new subfolder of it instead.
            if game_files.install_state(chosen) == "not_empty":
                chosen = os.path.join(chosen, "Nexus Anima")
            self.pathEdit.setText(chosen)

    def _describe(self, *_):
        folder = self.folder()
        self.state = game_files.install_state(folder)
        free_text, free = _free_text(folder)
        error = False
        if self.state == "new":
            text = tr("将安装到这个文件夹。") + (" " + free_text if free_text else "")
            if free is not None and free < GAME_SIZE_HINT:
                text = tr("这个磁盘空间可能不够（需要约 17 GB）。") + free_text
                error = True
            self.yesButton.setText(tr("开始安装"))
        elif self.state == "resume":
            text = tr("这里有一次没完成的安装，会从中断处继续。") + (" " + free_text if free_text else "")
            self.yesButton.setText(tr("继续安装"))
        elif self.state == "installed":
            text = tr("这里已经有游戏（{exe}），点「使用」直接设为游戏路径，不用下载。").format(exe=GAME_EXE)
            self.yesButton.setText(tr("使用"))
        elif self.state == "not_empty":
            text = tr("这个文件夹里有其他文件。请选择空文件夹，或在路径末尾加一个新文件夹名。")
            error = True
            self.yesButton.setText(tr("开始安装"))
        else:
            text = tr("请填写完整的文件夹路径，例如 {example}").format(example=game_files.default_install_folder())
            error = True
            self.yesButton.setText(tr("开始安装"))
        self.stateLabel.setText(text)
        self.stateLabel.setStyleSheet(f"color: {ERROR_COLOR};" if error else "")
        self.yesButton.setEnabled(self.state in ("new", "resume", "installed"))

    def validate(self):
        self._describe()
        return self.state in ("new", "resume", "installed")
