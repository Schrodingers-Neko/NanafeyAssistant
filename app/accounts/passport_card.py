"""The Accounts page's Miyoushe / HoYoLAB sign-ins, compact, in the account column under the game accounts.

Each sign-in: avatar, nickname, what it found (its Nexus Anima character, or how many), today's daily
check-in, a check-in button, refresh, and sign out and the check-in settings in its "…" menu. The section's
header has the sign-in link.
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (Action, CaptionLabel, FluentIcon, PushButton, RoundMenu, StrongBodyLabel, TransparentPushButton,
                            TransparentToolButton)

from app.pages.common import popup_menu, secondary
from module.hoyo import checkin
from module.localization import tr
from .avatar import Avatar

SERVER_NAMES = {"cn": "米游社", "global": "HoYoLAB"}
ERROR_COLOR = "#c42b1c"


def role_text(model, passport):
    """「幸福测试1服 · Lv.38」 for one Nexus Anima character, 「3 个角色」 for several."""
    roles = model.game_roles(passport)
    if not roles:
        return tr("没有找到《崩坏：因缘精灵》角色")
    if len(roles) > 1:
        return tr("{count} 个《崩坏：因缘精灵》角色").format(count=len(roles))
    role = roles[0]
    return " · ".join(filter(None, (role.region_name or role.region, f"Lv.{role.level}" if role.level else "")))


def checkin_text(model, passport):
    """Today's check-in in a few words, and whether something needs attention. ("", False) when the
    sign-in has nothing to check in."""
    if not checkin.chosen_roles(passport):
        return "", False
    if passport.id in model.checking:
        return tr("正在签到…"), False
    results = model.checkin_results(passport.id)
    if results is None:
        return tr("今天还没签到"), False
    done, total = checkin.summary(results)
    if done == total:
        return tr("今日已签到 {done}/{total}").format(done=done, total=total), False
    from tasks.hoyo.checkin import game_name
    first = next(r for r in results if not r.ok)
    problem = tr(checkin.SHORT_TEXT.get(first.state, "签到失败"))
    if first.game:
        problem = f"{game_name(first.game)} {problem}"
    return tr("今日签到 {done}/{total}").format(done=done, total=total) + " · " + problem, True


class PassportRow(QWidget):
    refreshClicked = Signal(str)
    signOutClicked = Signal(str)
    signInAgainClicked = Signal(str)    # The server ("cn" / "global") to sign in to again
    checkInClicked = Signal(str)
    checkinSettingsClicked = Signal(str)

    def __init__(self, model, passport, parent=None):
        super().__init__(parent)
        self.passport = passport
        pendant = model.pendant(passport)
        self.avatar = Avatar(30 if pendant is None else 40, self)  # The frame goes around the 30 px photo.
        self.avatar.setAccount(0, passport.nickname or tr("因缘师"), pixmap=model.avatar(passport), pendant=pendant)
        self.nameLabel = StrongBodyLabel(passport.nickname or tr("米游社用户"), self)
        server = tr(SERVER_NAMES.get(passport.server, passport.server))
        self.lineLabel = secondary(CaptionLabel(self))
        if passport.status == "expired":
            self.lineLabel.setText(tr("登录已失效，请重新登录"))
            self.lineLabel.setStyleSheet(f"color: {ERROR_COLOR};")
        elif passport.id in model.busy:
            self.lineLabel.setText(f"{server} · " + tr("正在读取米游社资料…"))
        elif not passport.nickname:
            self.lineLabel.setText(f"{server} · " + tr("资料没有读取成功，点右侧刷新重试"))
        else:
            self.lineLabel.setText(f"{server} · " + role_text(model, passport))
        self.lineLabel.setToolTip(self.lineLabel.text())
        self.checkinLabel = CaptionLabel(self)
        status, bad = checkin_text(model, passport) if passport.status == "ok" else ("", False)
        self.checkinLabel.setText(status)
        self.checkinLabel.setToolTip(self._checkinDetails(model, passport))
        if bad:
            self.checkinLabel.setStyleSheet(f"color: {ERROR_COLOR};")
        else:
            secondary(self.checkinLabel)
        self.checkinLabel.setVisible(bool(status))
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(self.nameLabel)
        text.addWidget(self.lineLabel)
        text.addWidget(self.checkinLabel)
        self.refreshButton = TransparentToolButton(FluentIcon.SYNC, self)
        self.refreshButton.setFixedSize(30, 30)
        self.refreshButton.setToolTip(tr("刷新头像、昵称和角色"))
        self.refreshButton.setEnabled(passport.id not in model.busy and passport.status == "ok")
        self.refreshButton.clicked.connect(lambda: self.refreshClicked.emit(passport.id))
        self.checkinButton = TransparentToolButton(FluentIcon.CALENDAR, self)
        self.checkinButton.setFixedSize(30, 30)
        self.checkinButton.setToolTip(tr("立即签到"))
        self.checkinButton.setVisible(bool(status))
        self.checkinButton.setEnabled(passport.id not in model.checking)
        self.checkinButton.clicked.connect(lambda: self.checkInClicked.emit(passport.id))
        self.signInButton = PushButton(tr("重新登录"), self)
        self.signInButton.setFixedHeight(28)
        self.signInButton.clicked.connect(lambda: self.signInAgainClicked.emit(passport.server))
        expired = passport.status == "expired"
        self.signInButton.setVisible(expired)
        self.refreshButton.setVisible(not expired)
        self.moreButton = TransparentToolButton(FluentIcon.MORE, self)
        self.moreButton.setFixedSize(30, 30)
        self.moreButton.clicked.connect(self._openMenu)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 6, 8, 6)
        row.setSpacing(10)
        row.addWidget(self.avatar, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addLayout(text, 1)
        row.addWidget(self.checkinButton)
        row.addWidget(self.refreshButton)
        row.addWidget(self.signInButton)
        row.addWidget(self.moreButton)

    @staticmethod
    def _checkinDetails(model, passport):
        results = model.checkin_results(passport.id)
        if not results:
            return ""
        from tasks.hoyo.checkin import describe
        return "\n".join(describe(r) for r in results)

    def _openMenu(self):
        menu = RoundMenu(parent=self)
        menu.addAction(Action(FluentIcon.SYNC, tr("刷新头像、昵称和角色"),
                              triggered=lambda: self.refreshClicked.emit(self.passport.id)))
        if self.passport.status == "ok":
            menu.addAction(Action(FluentIcon.CALENDAR, tr("每日签到设置…"),
                                  triggered=lambda: self.checkinSettingsClicked.emit(self.passport.id)))
        menu.addSeparator()
        menu.addAction(Action(FluentIcon.CLOSE, tr("退出登录…"), triggered=lambda: self.signOutClicked.emit(self.passport.id)))
        popup_menu(self, menu, self.moreButton.mapToGlobal(self.moreButton.rect().bottomLeft()))


class PassportSection(QWidget):
    """「米游社登录」：小标题加扫码登录，下面每个登录一行。"""
    signInClicked = Signal()
    refreshClicked = Signal(str)
    signOutClicked = Signal(str)
    signInAgainClicked = Signal(str)

    def __init__(self, model, parent=None):
        super().__init__(parent)
        self.model = model
        self.titleLabel = secondary(CaptionLabel(self))
        self.signInButton = TransparentPushButton(FluentIcon.QRCODE, "", self)
        self.signInButton.clicked.connect(self.signInClicked)
        self.hintLabel = secondary(CaptionLabel(self))
        self.hintLabel.setWordWrap(True)
        self.hintLabel.setContentsMargins(14, 0, 14, 6)
        head = QHBoxLayout()
        head.setContentsMargins(14, 6, 6, 0)
        head.addWidget(self.titleLabel)
        head.addStretch(1)
        head.addWidget(self.signInButton)
        self.rowsLayout = QVBoxLayout()
        self.rowsLayout.setSpacing(0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 4)
        layout.setSpacing(0)
        layout.addLayout(head)
        layout.addWidget(self.hintLabel)
        layout.addLayout(self.rowsLayout)
        self.rows = []
        model.changed.connect(self.render)
        self.render()

    def render(self):
        for row in self.rows:
            self.rowsLayout.removeWidget(row)
            row.hide()  # deleteLater waits for the event loop; until then it would still paint.
            row.deleteLater()
        self.rows = []
        passports = self.model.passports()
        self.titleLabel.setText(tr("米游社 / HoYoLAB 登录"))
        self.signInButton.setText(tr("登录"))
        self.hintLabel.setText(tr("登录后显示头像和昵称，并按 UID 找到你的角色"))
        self.hintLabel.setVisible(not passports)
        for passport in passports:
            row = PassportRow(self.model, passport, self)
            row.refreshClicked.connect(self.refreshClicked)
            row.signOutClicked.connect(self.signOutClicked)
            row.signInAgainClicked.connect(self.signInAgainClicked)
            row.checkInClicked.connect(self.checkIn)
            row.checkinSettingsClicked.connect(self.openCheckinSettings)
            self.rowsLayout.addWidget(row)
            self.rows.append(row)

    def checkIn(self, pid):
        self.model.check_in(pid)

    def openCheckinSettings(self, pid):
        passport = next((p for p in self.model.passports() if p.id == pid), None)
        if passport is None:
            return None
        from .checkin_dialog import CheckinDialog
        dialog = CheckinDialog(self.model, passport, self.window())
        dialog.open() if self._nonBlocking else dialog.exec()
        return dialog

    _nonBlocking = False    # Tests open the dialog without waiting on it
