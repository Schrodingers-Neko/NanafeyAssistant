"""The Accounts page's Miyoushe / HoYoLAB sign-ins, at the top of the page, full width.

The section's heading has the 每天自动签到 switch and the sign-in button. Each sign-in is a card: avatar,
nickname, what it found (its Nexus Anima character, or how many), today's daily check-in, 立即签到 and
签到设置, refresh, and sign out in its "…" menu. Characters it found that aren't game accounts yet are listed
on the card, each with 添加为游戏账号. A sign-in Miyoushe no longer accepts has a warning outline and
重新登录 in place of the other buttons.
"""
from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (Action, BodyLabel, CaptionLabel, FluentIcon, PrimaryPushButton, PushButton, RoundMenu,
                            SimpleCardWidget, StrongBodyLabel, TransparentPushButton, TransparentToolButton)

from app.pages import style
from app.pages.common import Divider, bare_switch, popup_menu, secondary, style_primary
from module.hoyo import checkin
from module.localization import tr
from .avatar import Avatar
from .found import FoundRoles

SERVER_NAMES = {"cn": "米游社", "global": "HoYoLAB"}
ERROR_COLOR = "#c42b1c"
AVATAR = 40
AVATAR_WITH_FRAME = 52    # The frame goes around the 40 px photo.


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
        return tr("今日未签到"), False
    done, total = checkin.summary(results)
    if done == total:
        return tr("今日已签到 {done}/{total}").format(done=done, total=total), False
    from tasks.hoyo.checkin import game_name
    first = next(r for r in results if not r.ok)
    problem = tr(checkin.SHORT_TEXT.get(first.state, "签到失败"))
    if first.game:
        problem = f"{game_name(first.game)} {problem}"
    return tr("今日签到 {done}/{total}").format(done=done, total=total) + " · " + problem, True


def _config():
    from module.config import cfg
    return cfg


class PassportRow(SimpleCardWidget):
    """One sign-in's card."""
    refreshClicked = Signal(str)
    signOutClicked = Signal(str)
    signInAgainClicked = Signal(str)    # The server ("cn" / "global") to sign in to again
    checkInClicked = Signal(str)
    checkinSettingsClicked = Signal(str)
    addClicked = Signal(str, str, str)  # A found character: uid, server, name

    def __init__(self, model, passport, parent=None, *, found=()):
        super().__init__(parent)
        self.setBorderRadius(8)
        self.passport = passport
        self.expired = passport.status == "expired"
        pendant = model.pendant(passport)
        self.avatar = Avatar(AVATAR if pendant is None else AVATAR_WITH_FRAME, self)
        self.avatar.setAccount(0, passport.nickname or tr("因缘师"), pixmap=model.avatar(passport), pendant=pendant)
        self.nameLabel = StrongBodyLabel(passport.nickname or tr("米游社用户"), self)
        server = tr(SERVER_NAMES.get(passport.server, passport.server))
        self.lineLabel = secondary(CaptionLabel(self))
        if self.expired:
            self.lineLabel.setText(tr("登录已失效，请重新登录"))
            self.lineLabel.setStyleSheet(f"color: {style.status_line('warning').name()};")
        elif passport.id in model.busy:
            self.lineLabel.setText(f"{server} · " + tr("正在加载米游社资料…"))
        elif not passport.nickname:
            self.lineLabel.setText(f"{server} · " + tr("资料加载失败，点击右侧刷新重试"))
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
        self.checkinButton = PushButton(FluentIcon.CALENDAR, tr("立即签到"), self)
        self.checkinButton.setVisible(bool(status))
        self.checkinButton.setEnabled(passport.id not in model.checking)
        self.checkinButton.clicked.connect(lambda: self.checkInClicked.emit(passport.id))
        self.settingsButton = TransparentPushButton(FluentIcon.SETTING, tr("签到设置"), self)
        self.settingsButton.setVisible(passport.status == "ok" and bool(checkin.checkable_roles(passport)))
        self.settingsButton.clicked.connect(lambda: self.checkinSettingsClicked.emit(passport.id))
        self.refreshButton = TransparentToolButton(FluentIcon.SYNC, self)
        self.refreshButton.setFixedSize(32, 32)
        self.refreshButton.setToolTip(tr("刷新头像、昵称和角色"))
        self.refreshButton.setEnabled(passport.id not in model.busy and passport.status == "ok")
        self.refreshButton.clicked.connect(lambda: self.refreshClicked.emit(passport.id))
        self.signInButton = PrimaryPushButton(FluentIcon.PEOPLE, tr("重新登录"), self)
        style_primary(self.signInButton)
        self.signInButton.clicked.connect(lambda: self.signInAgainClicked.emit(passport.server))
        self.signInButton.setVisible(self.expired)
        self.refreshButton.setVisible(not self.expired)
        self.moreButton = TransparentToolButton(FluentIcon.MORE, self)
        self.moreButton.setFixedSize(32, 32)
        self.moreButton.setToolTip(tr("更多"))
        self.moreButton.clicked.connect(self._openMenu)
        top = QHBoxLayout()
        top.setContentsMargins(16, 12, 10, 12)
        top.setSpacing(12)
        top.addWidget(self.avatar, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addLayout(text, 1)
        top.addWidget(self.checkinButton, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(self.settingsButton, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(self.signInButton, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(self.refreshButton, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(self.moreButton, 0, Qt.AlignmentFlag.AlignVCenter)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(top)
        # The characters it found that aren't game accounts yet.
        self.found = FoundRoles(self)
        self.found.addClicked.connect(self.addClicked)
        self.found.setRoles(found)
        if self.found.rows:
            layout.addWidget(Divider(self, inset=16))
            layout.addWidget(self.found)
            layout.addSpacing(4)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.expired:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(style.status_line("warning"), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            radius = self.getBorderRadius()
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), radius, radius)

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
    """「米游社 / HoYoLAB」：标题、每天自动签到开关和登录按钮，下面每个登录一张卡片。"""
    signInClicked = Signal()
    refreshClicked = Signal(str)
    signOutClicked = Signal(str)
    signInAgainClicked = Signal(str)
    addClicked = Signal(str, str, str)    # A found character to save as a game account: uid, server, name

    def __init__(self, model, parent=None, *, config=None):
        super().__init__(parent)
        self.model = model
        self._config = config
        self._found = {}        # Passport id → the (passport, role) pairs it found and nobody added yet
        self.titleLabel = StrongBodyLabel(self)
        self.titleLabel.setFont(style.strong(16))
        self.hintLabel = secondary(CaptionLabel(self))
        self.hintLabel.setWordWrap(True)
        self.autoLabel = BodyLabel(self)
        self.autoSwitch = bare_switch(self)
        self.autoSwitch.checkedChanged.connect(self._setAuto)
        self.signInButton = TransparentPushButton(FluentIcon.QRCODE, "", self)
        self.signInButton.clicked.connect(self.signInClicked)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(self.titleLabel)
        texts.addWidget(self.hintLabel)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(10)
        head.addLayout(texts, 1)
        head.addWidget(self.autoLabel, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addWidget(self.autoSwitch, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addSpacing(6)
        head.addWidget(self.signInButton, 0, Qt.AlignmentFlag.AlignVCenter)
        self.rowsLayout = QVBoxLayout()
        self.rowsLayout.setSpacing(8)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(head)
        layout.addLayout(self.rowsLayout)
        self.rows = []
        model.changed.connect(self.render)
        self.render()

    def config(self):
        return self._config if self._config is not None else _config()

    def setFound(self, found):
        """found: (passport, role) pairs from PassportModel.unclaimed(); shown on their sign-in's card."""
        grouped = {}
        for passport, role in found:
            grouped.setdefault(passport.id, []).append((passport, role))
        key = {pid: [role.game_uid for _p, role in pairs] for pid, pairs in grouped.items()}
        if key != {pid: [role.game_uid for _p, role in pairs] for pid, pairs in self._found.items()}:
            self._found = grouped
            self.render()

    def foundRows(self):
        return [found for row in self.rows for found in row.found.rows]

    def render(self):
        for row in self.rows:
            self.rowsLayout.removeWidget(row)
            row.hide()  # deleteLater waits for the event loop; until then it would still paint.
            row.deleteLater()
        self.rows = []
        passports = self.model.passports()
        self.titleLabel.setText(tr("米游社 / HoYoLAB"))
        self.signInButton.setText(tr("登录") if not passports else tr("登录其他账号"))
        self.hintLabel.setText(tr("登录后可显示头像和昵称、每日自动签到，并按 UID 查找你的角色"))
        self.hintLabel.setVisible(not passports)
        self.autoLabel.setText(tr("每天自动签到"))
        self.autoSwitch.setAccessibleName(tr("每天自动签到"))
        self.autoSwitch.setToolTip(tr("小助手运行期间每天自动签到"))
        checks = any(p.status == "ok" and checkin.checkable_roles(p) for p in passports)
        self.autoLabel.setVisible(checks)
        self.autoSwitch.setVisible(checks)
        if checks:
            from tasks.hoyo.checkin import AUTO
            try:
                on = bool(self.config().get_value(AUTO, True))
            except Exception:
                on = True
            self.autoSwitch.blockSignals(True)
            self.autoSwitch.setChecked(on)
            self.autoSwitch.blockSignals(False)
        for passport in passports:
            row = PassportRow(self.model, passport, self, found=self._found.get(passport.id, ()))
            row.refreshClicked.connect(lambda pid: self._later(self.refreshClicked.emit, pid))
            row.signOutClicked.connect(lambda pid: self._later(self.signOutClicked.emit, pid))
            row.signInAgainClicked.connect(lambda server: self._later(self.signInAgainClicked.emit, server))
            row.checkInClicked.connect(lambda pid: self._later(self.checkIn, pid))
            row.checkinSettingsClicked.connect(lambda pid: self._later(self.openCheckinSettings, pid))
            row.addClicked.connect(lambda uid, server, name: self._later(self.addClicked.emit, uid, server, name))
            self.rowsLayout.addWidget(row)
            self.rows.append(row)

    def _setAuto(self, on):
        from tasks.hoyo.checkin import AUTO
        self.config().set_value(AUTO, bool(on))

    def _later(self, action, *args):
        """Run what a card's button or menu starts after the card's own click has returned. It often opens a
        dialog with its own event loop, and a dialog opened inside the click could outlive the card: saving it,
        or a check-in finishing meanwhile, re-renders and deletes the card while its click is still on the
        stack, and returning into it crashed the program (access violation, 2026-12-02). The timer belongs to
        this section, which isn't re-rendered, so it can't be lost with a card."""
        QTimer.singleShot(0, self, lambda: action(*args))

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
