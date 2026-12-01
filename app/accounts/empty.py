"""还没有保存账号时：先登录米游社，找到你的角色后一键添加（PLAN.md，M5 第 1 步「米游社优先」）。

导入游戏当前的登录退到下面的链接，给不用米游社的人。登录米游社以后，卡片换成这个登录和它找到的角色。
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, CaptionLabel, FluentIcon, IconWidget, PrimaryPushButton, SimpleCardWidget,
                            StrongBodyLabel, TitleLabel, qconfig)

from app.overview.widgets import LinkButton, Pill
from app.pages import style
from app.pages.common import NoticeStrip, secondary, style_primary
from module.localization import tr
from .avatar import Avatar
from .found import FoundRoles

CARD_WIDTH = 520


class EmptyAccounts(QWidget):
    addClicked = Signal()                     # Import the game's current login
    signInClicked = Signal()
    hoyolabClicked = Signal()
    roleAddClicked = Signal(str, str, str)    # uid, server, name

    def __init__(self, parent=None):
        super().__init__(parent)
        self.titleLabel = TitleLabel(self)
        self.titleLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.textLabel = secondary(BodyLabel(self))
        self.textLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.textLabel.setWordWrap(True)
        self.notice = NoticeStrip(self, kind="info")
        self.notice.setMaximumWidth(CARD_WIDTH)
        self.notice.hide()
        # The sign-in card.
        self.card = SimpleCardWidget(self)
        self.card.setBorderRadius(8)
        self.card.setFixedWidth(CARD_WIDTH)
        self.iconBox = QWidget(self.card)
        self.iconBox.setFixedSize(40, 40)
        self.iconWidget = IconWidget(FluentIcon.QRCODE, self.iconBox)
        self.iconWidget.setGeometry(10, 10, 20, 20)
        self.cardTitle = StrongBodyLabel(self.card)
        self.cardTitle.setFont(style.strong(16))
        self.pill = Pill(self.card)
        self.cardText = secondary(BodyLabel(self.card))
        self.cardText.setWordWrap(True)
        self.passportRow = QWidget(self.card)
        self.passportAvatar = Avatar(30, self.passportRow)
        self.passportLabel = StrongBodyLabel(self.passportRow)
        row = QHBoxLayout(self.passportRow)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(10)
        row.addWidget(self.passportAvatar)
        row.addWidget(self.passportLabel, 1)
        self.passportRow.hide()
        self.found = FoundRoles(self.card)
        self.found.addClicked.connect(self.roleAddClicked)
        self.signInButton = PrimaryPushButton(FluentIcon.QRCODE, "", self.card)
        self.signInButton.clicked.connect(self.signInClicked)
        title = QHBoxLayout()
        title.setSpacing(8)
        title.addWidget(self.cardTitle)
        title.addWidget(self.pill)
        title.addStretch(1)
        column = QVBoxLayout(self.card)
        column.setContentsMargins(22, 20, 22, 20)
        column.setSpacing(10)
        column.addWidget(self.iconBox)
        column.addLayout(title)
        column.addWidget(self.cardText)
        column.addWidget(self.passportRow)
        column.addWidget(self.found)
        column.addWidget(self.signInButton, 0, Qt.AlignmentFlag.AlignLeft)
        # The other way in, for people who don't use Miyoushe.
        self.otherLabel = secondary(CaptionLabel(self))
        self.addButton = LinkButton("", self, size=13)
        self.addButton.clicked.connect(self.addClicked)
        other = QHBoxLayout()
        other.setSpacing(6)
        other.addStretch(1)
        other.addWidget(self.otherLabel)
        other.addWidget(self.addButton)
        other.addStretch(1)
        self.globalLabel = secondary(CaptionLabel(self))
        self.hoyolabButton = LinkButton("", self, size=13)
        self.hoyolabButton.clicked.connect(self.hoyolabClicked)
        hoyolab = QHBoxLayout()
        hoyolab.setSpacing(6)
        hoyolab.addStretch(1)
        hoyolab.addWidget(self.globalLabel)
        hoyolab.addWidget(self.hoyolabButton)
        hoyolab.addStretch(1)
        cards = QHBoxLayout()
        cards.addStretch(1)
        cards.addWidget(self.card)
        cards.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 12, 24)
        layout.setSpacing(14)
        layout.addStretch(2)
        layout.addWidget(self.titleLabel)
        layout.addWidget(self.textLabel)
        layout.addWidget(self.notice, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(6)
        layout.addLayout(cards)
        layout.addSpacing(4)
        layout.addLayout(other)
        layout.addLayout(hoyolab)
        layout.addStretch(3)
        qconfig.themeChanged.connect(self.restyle)
        qconfig.themeColorChanged.connect(self.restyle)
        self._passport = None
        self.retranslateUi()
        self.restyle()

    @staticmethod
    def introduction():
        return tr("登录后会显示你的头像和昵称，并找到你在《崩坏：因缘精灵》的角色，一键添加为账号")

    def retranslateUi(self):
        self.titleLabel.setText(tr("先登录米游社"))
        self.textLabel.setText(self.introduction())
        self.otherLabel.setText(tr("不用米游社？"))
        self.addButton.setText(tr("从游戏当前的登录导入"))
        self.globalLabel.setText(tr("玩国际服？"))
        self.hoyolabButton.setText(tr("登录 HoYoLAB"))
        self.pill.setPill(tr("推荐"), "accent")
        self._describe()

    def _describe(self):
        passport, found = self._passport, self.found.rows
        self.pill.setVisible(passport is None)
        if passport is None:
            self.cardTitle.setText(tr("扫码登录米游社"))
            self.cardText.setText(tr("用米游社 App 扫描二维码，并在手机上确认登录。"))
            self.signInButton.setText(tr("扫码登录"))
        else:
            self.cardTitle.setText(tr("已登录米游社"))
            self.cardText.setText(tr("点「添加」把角色保存为账号。") if found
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
        self._describe()

    def setReason(self, reason):
        """Saved game logins can't be used here (not Windows, the desktop twin…): say why; Miyoushe still works."""
        self.notice.setText(reason)
        self.notice.setVisible(bool(reason))
        self.addButton.setEnabled(not reason)

    def restyle(self, *_):
        background, _foreground = style.status_colors("accent")
        self.iconBox.setStyleSheet(
            f"background: rgba({background.red()}, {background.green()}, {background.blue()}, {background.alphaF():.3f});"
            "border-radius: 8px;")
        style_primary(self.signInButton)
