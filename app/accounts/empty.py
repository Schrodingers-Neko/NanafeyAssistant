"""还没有保存账号时：两种添加方式。推荐扫码登录米游社（显示头像，找到角色后一键添加），也可以导入游戏当前的登录。

登录米游社以后，左边的卡片换成这个登录和它找到的角色。
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, FluentIcon, IconWidget, PrimaryPushButton, PushButton,
                            SimpleCardWidget, StrongBodyLabel, TitleLabel, qconfig)

from app.overview.widgets import Pill
from app.pages import style
from app.pages.common import NoticeStrip, secondary, style_primary
from module.localization import tr
from .avatar import Avatar
from .found import FoundRoles

PATH_WIDTH = 360


class PathCard(SimpleCardWidget):
    """One way to add an account: icon, title, explanation and its button."""

    def __init__(self, icon, button, parent=None):
        super().__init__(parent)
        self.setBorderRadius(8)
        self.setFixedWidth(PATH_WIDTH)
        self.iconBox = QWidget(self)
        self.iconBox.setFixedSize(40, 40)
        self.iconWidget = IconWidget(icon, self.iconBox)
        self.iconWidget.setGeometry(10, 10, 20, 20)
        self.titleLabel = StrongBodyLabel(self)
        self.titleLabel.setFont(style.strong(16))
        self.pill = Pill(self)
        self.pill.hide()
        self.textLabel = secondary(BodyLabel(self))
        self.textLabel.setWordWrap(True)
        self.button = button
        button.setParent(self)
        title = QHBoxLayout()
        title.setSpacing(8)
        title.addWidget(self.titleLabel)
        title.addWidget(self.pill)
        title.addStretch(1)
        self.extra = QVBoxLayout()
        self.extra.setSpacing(0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)
        layout.addWidget(self.iconBox)
        layout.addLayout(title)
        layout.addWidget(self.textLabel)
        layout.addLayout(self.extra)
        layout.addStretch(1)
        layout.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)

    def restyle(self):
        background, foreground = style.status_colors("accent")
        self.iconBox.setStyleSheet(
            f"background: rgba({background.red()}, {background.green()}, {background.blue()}, {background.alphaF():.3f});"
            "border-radius: 8px;")


class EmptyAccounts(QWidget):
    addClicked = Signal()                     # Import the game's current login
    signInClicked = Signal()
    roleAddClicked = Signal(str, str, str)    # uid, server, name

    def __init__(self, parent=None):
        super().__init__(parent)
        self.titleLabel = TitleLabel(self)
        self.titleLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.textLabel = secondary(BodyLabel(self))
        self.textLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.textLabel.setWordWrap(True)
        self.notice = NoticeStrip(self, kind="info")
        self.notice.setMaximumWidth(2 * PATH_WIDTH + 16)
        self.notice.hide()
        self.signInButton = PrimaryPushButton(FluentIcon.QRCODE, "", self)
        self.signInButton.clicked.connect(self.signInClicked)
        self.miyoushe = PathCard(FluentIcon.QRCODE, self.signInButton, self)
        self.addButton = PushButton(FluentIcon.ADD, "", self)
        self.addButton.clicked.connect(self.addClicked)
        self.game = PathCard(FluentIcon.GAME, self.addButton, self)
        # Signed in: who, and the characters it found.
        self.passportRow = QWidget(self.miyoushe)
        self.passportAvatar = Avatar(30, self.passportRow)
        self.passportLabel = StrongBodyLabel(self.passportRow)
        row = QHBoxLayout(self.passportRow)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(10)
        row.addWidget(self.passportAvatar)
        row.addWidget(self.passportLabel, 1)
        self.found = FoundRoles(self.miyoushe)
        self.found.addClicked.connect(self.roleAddClicked)
        self.miyoushe.extra.addWidget(self.passportRow)
        self.miyoushe.extra.addWidget(self.found)
        self.passportRow.hide()
        paths = QHBoxLayout()
        paths.setSpacing(16)
        paths.addStretch(1)
        paths.addWidget(self.miyoushe)
        paths.addWidget(self.game)
        paths.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 12, 24)
        layout.setSpacing(14)
        layout.addStretch(2)
        layout.addWidget(self.titleLabel)
        layout.addWidget(self.textLabel)
        layout.addWidget(self.notice, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(8)
        layout.addLayout(paths)
        layout.addStretch(3)
        qconfig.themeChanged.connect(self.restyle)
        qconfig.themeColorChanged.connect(self.restyle)
        self._passport = None
        self.retranslateUi()
        self.restyle()

    @staticmethod
    def introduction():
        return tr("两种方式都可以，之后也能再补上另一种")

    def retranslateUi(self):
        self.titleLabel.setText(tr("先添加你的账号"))
        self.textLabel.setText(self.introduction())
        self.game.titleLabel.setText(tr("从当前游戏登录导入"))
        self.game.textLabel.setText(tr("先启动游戏、登录并进入游戏，再回到这里保存它的登录。多账号轮流需要每个账号都保存一次。"))
        self.addButton.setText(tr("导入当前登录"))
        self.miyoushe.pill.setPill(tr("推荐"), "accent")
        self._describeMiyoushe()

    def _describeMiyoushe(self):
        passport, found = self._passport, self.found.rows
        self.miyoushe.pill.setVisible(passport is None)
        if passport is None:
            self.miyoushe.titleLabel.setText(tr("扫码登录米游社"))
            self.miyoushe.textLabel.setText(tr("用米游社 App 扫码。显示你的头像和昵称，自动找到你在《崩坏：因缘精灵》的角色，一键添加为账号。"))
            self.signInButton.setText(tr("扫码登录"))
        else:
            self.miyoushe.titleLabel.setText(tr("已登录米游社"))
            self.miyoushe.textLabel.setText(
                tr("找到下面的角色，点「添加」保存为账号。之后在游戏里登录它，再保存它的登录。") if found
                else tr("没有找到《崩坏：因缘精灵》角色。可以换一个米游社账号，或者从游戏当前的登录导入。"))
            self.signInButton.setText(tr("再登录一个"))

    def setPassports(self, model, found):
        """model：PassportModel；found：它找到、还没添加的 (passport, role)。"""
        self._passport = model.primary() if model is not None else None
        self.found.setRoles(found)
        if self._passport is not None:
            self.passportAvatar.setAccount(0, self._passport.nickname or tr("因缘师"), pixmap=model.avatar(self._passport))
            self.passportLabel.setText(self._passport.nickname or tr("米游社用户"))
        self.passportRow.setVisible(self._passport is not None)
        self._describeMiyoushe()

    def setReason(self, reason):
        """Accounts can't be used here (not Windows, the desktop twin…): say why; Miyoushe still works."""
        self.notice.setText(reason)
        self.notice.setVisible(bool(reason))
        self.addButton.setEnabled(not reason)

    def restyle(self, *_):
        for card in (self.miyoushe, self.game):
            card.restyle()
        style_primary(self.signInButton)
