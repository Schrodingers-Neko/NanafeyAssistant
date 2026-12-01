"""The Accounts page's Miyoushe / HoYoLAB card: who's signed in, their Nexus Anima role, sign in and out."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (CaptionLabel, FluentIcon, PrimaryPushButton, PushButton, SimpleCardWidget, StrongBodyLabel,
                            TransparentPushButton, TransparentToolButton)

from app.pages.common import secondary, style_primary
from module.accounts.store import masked_uid
from module.localization import tr
from .avatar import Avatar

SERVER_NAMES = {"cn": "米游社", "global": "HoYoLAB"}


def role_text(model, passport):
    roles = model.game_roles(passport)
    if not roles:
        return tr("没有找到《崩坏：因缘精灵》角色")
    role = roles[0]
    text = tr("因缘精灵：{server} · Lv.{level} · UID {uid}").format(
        server=role.region_name or role.region, level=role.level, uid=masked_uid(role.game_uid))
    return text + (" · " + tr("另有 {count} 个角色").format(count=len(roles) - 1) if len(roles) > 1 else "")


class PassportRow(QWidget):
    refreshClicked = Signal(str)
    signOutClicked = Signal(str)

    def __init__(self, model, passport, parent=None):
        super().__init__(parent)
        self.passport = passport
        self.avatar = Avatar(40, self)
        self.avatar.setAccount(0, passport.nickname or tr("因缘师"), pixmap=model.avatar(passport))
        self.nameLabel = StrongBodyLabel(passport.nickname or tr("米游社用户"), self)
        server = tr(SERVER_NAMES.get(passport.server, passport.server))
        self.lineLabel = secondary(CaptionLabel(f"{server} · " + role_text(model, passport), self))
        if passport.status == "expired":
            self.lineLabel.setText(tr("登录已失效，请重新扫码登录"))
            self.lineLabel.setStyleSheet("color: #c42b1c;")
        elif passport.id in model.busy:
            self.lineLabel.setText(f"{server} · " + tr("正在读取米游社资料…"))
        elif not passport.nickname:
            self.lineLabel.setText(f"{server} · " + tr("资料没有读取成功，点右侧刷新重试"))
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(self.nameLabel)
        text.addWidget(self.lineLabel)
        self.refreshButton = TransparentToolButton(FluentIcon.SYNC, self)
        self.refreshButton.setToolTip(tr("刷新头像、昵称和角色"))
        self.refreshButton.setEnabled(passport.id not in model.busy and passport.status == "ok")
        self.refreshButton.clicked.connect(lambda: self.refreshClicked.emit(passport.id))
        self.signOutButton = TransparentPushButton(tr("退出登录"), self)
        self.signOutButton.clicked.connect(lambda: self.signOutClicked.emit(passport.id))
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 4, 0, 4)
        row.setSpacing(12)
        row.addWidget(self.avatar, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addLayout(text, 1)
        row.addWidget(self.refreshButton)
        row.addWidget(self.signOutButton)


class PassportCard(SimpleCardWidget):
    signInClicked = Signal()
    refreshClicked = Signal(str)
    signOutClicked = Signal(str)

    def __init__(self, model, parent=None):
        super().__init__(parent)
        self.model = model
        self.titleLabel = StrongBodyLabel(self)
        self.hintLabel = secondary(CaptionLabel(self))
        self.hintLabel.setWordWrap(True)
        # Primary while nobody's signed in; a plain "add another" button after that.
        self.signInButton = PrimaryPushButton(FluentIcon.QRCODE, "", self)
        self.signInButton.clicked.connect(self.signInClicked)
        style_primary(self.signInButton)
        self.addButton = PushButton(FluentIcon.ADD, "", self)
        self.addButton.clicked.connect(self.signInClicked)
        head = QHBoxLayout()
        head.setSpacing(12)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(self.titleLabel)
        titles.addWidget(self.hintLabel)
        head.addLayout(titles, 1)
        head.addWidget(self.signInButton, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addWidget(self.addButton, 0, Qt.AlignmentFlag.AlignVCenter)
        self.rowsLayout = QVBoxLayout()
        self.rowsLayout.setSpacing(0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(6)
        layout.addLayout(head)
        layout.addLayout(self.rowsLayout)
        self.rows = []
        model.changed.connect(self.render)
        self.render()

    def render(self):
        for row in self.rows:
            self.rowsLayout.removeWidget(row)
            row.deleteLater()
        self.rows = []
        passports = self.model.passports()
        self.titleLabel.setText(tr("米游社账号"))
        self.signInButton.setText(tr("扫码登录"))
        self.addButton.setText(tr("再登录一个"))
        self.signInButton.setVisible(not passports)
        self.addButton.setVisible(bool(passports))
        if passports:
            self.hintLabel.setText(tr("显示你的米游社头像和昵称；游戏账号的 UID 和这里的角色一致时会自动关联"))
        else:
            self.hintLabel.setText(tr("扫码登录后显示你的米游社头像和昵称，并按 UID 认出你的《崩坏：因缘精灵》账号"))
        for passport in passports:
            row = PassportRow(self.model, passport, self)
            row.refreshClicked.connect(self.refreshClicked)
            row.signOutClicked.connect(self.signOutClicked)
            self.rowsLayout.addWidget(row)
            self.rows.append(row)
