"""侧栏头像打开的账号浮层：当前账号的资料卡、切换到其他账号、添加账号和进入账号页。

点任何一个账号都是「使用这个账号」：多账号轮流打开时换成正在查看和运行的账号，游戏没在运行时同时切换登录
（AccountModel.switch_to）。从侧栏底部的头像向上展开，不会超出窗口。
"""
from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (CaptionLabel, Flyout, FlyoutAnimationType, FlyoutViewBase, FluentIcon,
                            PrimaryPushButton, PushButton, ScrollArea, StrongBodyLabel)

from app.pages import style
from app.pages.common import Divider, secondary, style_primary
from module.localization import tr
from .account_list import STATUS, account_line, paint_pill, server_text
from .avatar import Avatar, linked, paint_avatar, paint_ghost

WIDTH = 332
MAX_ROWS = 6
PROBLEMS = ("expired", "no_login", "need_path", "failed", "partial", "running")


class _Row(QAbstractButton):
    """一行：账号、米游社找到的角色，或带图标的操作。"""

    def __init__(self, parent, *, info=None, role=None, text="", hint="", icon=None, status=None):
        super().__init__(parent)
        self.info, self.role, self._hint, self._icon = info, role, hint, icon
        self._status = status or ("idle", "")
        if info is not None:
            self.setText(info.name)
        elif role is not None:
            self.setText(" · ".join(filter(None, (role.region_name, f"Lv.{role.level}" if role.level else ""))))
        else:
            self.setText(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedHeight(52 if info is not None or role is not None else 38)
        self.setAccessibleName(" ".join(filter(None, (self.text(), self._line(), self._status[1]))))

    def _line(self):
        if self.info is not None:
            return account_line(self.info)
        if self.role is not None:
            return tr("来自米游社 · 点击添加")
        return self._hint

    def sizeHint(self):
        return QSize(WIDTH - 12, self.height())

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        rect = QRectF(self.rect())
        if self.underMouse() or self.hasFocus():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(style.selected_fill() if self.isDown() else style.hover_fill())
            painter.drawRoundedRect(rect, 6, 6)
        center = rect.center().y()
        align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        if self.info is None and self.role is None:
            self._icon.icon(color=style.muted()).paint(painter, 14, int(center) - 8, 16, 16)
            painter.setFont(style.font(14))
            painter.setPen(style.primary())
            text_width = painter.fontMetrics().horizontalAdvance(self.text())
            painter.drawText(QRectF(44, 0, rect.width() - 54, rect.height()), align, self.text())
            painter.setFont(style.font(12))
            painter.setPen(style.faint())
            space = rect.width() - 54 - text_width - 16
            painter.drawText(QRectF(rect.right() - 12 - space, 0, space, rect.height()),
                             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                             painter.fontMetrics().elidedText(self._hint, Qt.TextElideMode.ElideRight, int(space)))
            return
        avatar = QRectF(10, center - 17, 34, 34)
        if self.info is not None:
            link = linked(self.info.uid, self.info.server)
            paint_avatar(painter, avatar, self.info.color, self.info.name,
                         pixmap=link.photo if link else None)
        else:
            paint_ghost(painter, avatar)
        left, right = 56.0, rect.right() - 12
        kind, text = self._status
        if text:
            tone, glyph = STATUS.get(kind, ("neutral", None))
            right = paint_pill(painter, right, center, text, tone, glyph, maximum=int(rect.width() * 0.4)) - 8
        elif self.role is not None:
            painter.setFont(style.font(13))
            painter.setPen(style.link())
            label = tr("添加")
            label_width = painter.fontMetrics().horizontalAdvance(label)
            painter.drawText(QRectF(right - label_width, 0, label_width, rect.height()), align, label)
            right -= label_width + 10
        width = int(right - left)
        painter.setFont(style.strong(13))
        painter.setPen(style.muted() if self.role is not None else style.primary())
        painter.drawText(QRectF(left, center - 19, width, 20), align,
                         painter.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, width))
        painter.setFont(style.font(12))
        painter.setPen(style.muted())
        painter.drawText(QRectF(left, center + 1, width, 18), align,
                         painter.fontMetrics().elidedText(self._line(), Qt.TextElideMode.ElideRight, width))


class Profile(QWidget):
    """浮层顶部的资料卡：当前账号（或已登录的米游社），没有账号时给出两种添加方式。"""
    signInClicked = Signal()
    importClicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.avatar = Avatar(56, self)
        self.nameLabel = StrongBodyLabel(self)
        self.nameLabel.setFont(style.strong(16))
        self.lineLabel = secondary(CaptionLabel(self))
        self.miyousheLabel = secondary(CaptionLabel(self))
        self.stateLabel = CaptionLabel(self)
        self.stateLabel.hide()
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(self.nameLabel)
        texts.addWidget(self.lineLabel)
        texts.addWidget(self.miyousheLabel)
        texts.addWidget(self.stateLabel)
        head = QHBoxLayout()
        head.setContentsMargins(10, 10, 10, 10)
        head.setSpacing(14)
        head.addWidget(self.avatar, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addLayout(texts, 1)
        self.signInButton = PrimaryPushButton(FluentIcon.PEOPLE, tr("登录米游社 / HoYoLAB"), self)
        self.signInButton.clicked.connect(self.signInClicked)
        style_primary(self.signInButton)
        self.importButton = PushButton(FluentIcon.GAME, tr("不想登录？从游戏导入"), self)
        self.importButton.clicked.connect(self.importClicked)
        self.noteLabel = secondary(CaptionLabel(tr("国服使用米游社扫码或短信验证码登录，国际服使用 HoYoLAB 账号登录。登录后可显示头像，并自动查找你在《崩坏：因缘精灵》中的角色"), self))
        self.noteLabel.setWordWrap(True)
        self.guest = QWidget(self)
        column = QVBoxLayout(self.guest)
        column.setContentsMargins(10, 0, 10, 10)
        column.setSpacing(8)
        column.addWidget(self.signInButton)
        column.addWidget(self.importButton)
        column.addWidget(self.noteLabel)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(head)
        layout.addWidget(self.guest)

    def _setState(self, text, kind="error"):
        self.stateLabel.setText(text)
        self.stateLabel.setStyleSheet(f"color: {style.status_line(kind).name()};" if text else "")
        self.stateLabel.setVisible(bool(text))

    def setAccount(self, account, passports, switching=True):
        """account：AccountInfo、游戏当前登录的 Login，或 None。switching：有其他账号可以切换，
        这时才提醒没保存的游戏登录。"""
        primary = passports.primary() if passports is not None else None
        # What the sidebar avatar's mark is about: the daily check-in can't run or didn't finish.
        attention = passports.attention() if passports is not None else None
        self.guest.hide()
        self._setState("")
        if account is not None:
            link = linked(account.uid, account.server)
            name = account.name or tr("因缘师")
            self.avatar.setAccount(account.color, name, pixmap=link.photo if link else None,
                                   pendant=link.pendant if link else None)
            self.nameLabel.setText(name)
            line = [server_text(account.server), f"UID {account.masked}"]
            if link is not None and link.level:
                line.append(f"Lv.{link.level}")
            self.lineLabel.setText(" · ".join(filter(None, line)))
            if link is not None:
                self.miyousheLabel.setText(tr("米游社 · {name}").format(name=link.nickname or tr("米游社用户")))
            else:
                self.miyousheLabel.setText(tr("未关联米游社") if primary is not None else tr("未登录米游社"))
            if switching and getattr(account, "login", "") == "expired":
                self._setState(tr("保存的登录信息已过期，请在游戏中重新登录后保存"))
            elif switching and getattr(account, "login", "") == "missing":
                self._setState(tr("尚未保存此账号的登录信息，切换前需先保存"), "warning")
            elif not getattr(account, "saved", True):
                self._setState(tr("游戏当前登录的账号（未保存）"), "warning")
            elif link is not None and link.expired:
                self._setState(tr("米游社 / HoYoLAB 登录已失效，请在账号页重新登录"), "warning")
            elif attention is not None:
                self._setState(attention[1], attention[0])
            return
        if primary is not None:
            self.avatar.setAccount(0, primary.nickname or tr("因缘师"), pixmap=passports.avatar(primary),
                                   pendant=passports.pendant(primary))
            self.nameLabel.setText(primary.nickname or tr("米游社用户"))
            self.lineLabel.setText(tr("米游社 · 尚未添加游戏账号"))
            self.miyousheLabel.hide()
            if attention is not None:
                self._setState(attention[1], attention[0])
            return
        self.avatar.setAccount(0, tr("因缘师"))
        self.nameLabel.setText(tr("因缘师"))
        self.lineLabel.setText(tr("尚未添加账号"))
        self.miyousheLabel.hide()
        self.guest.show()


class AccountSwitcher(FlyoutViewBase):
    accountClicked = Signal(str)
    roleAddClicked = Signal(str, str, str)   # uid, server, name
    addClicked = Signal()
    signInClicked = Signal()
    manageClicked = Signal()

    def __init__(self, model, passports=None, parent=None):
        super().__init__(parent)
        active = model.active()
        infos = model.accounts()
        account = model.shown()
        switching = active or len(infos) >= 2
        self.profile = Profile(self)
        self.profile.setAccount(account, passports, switching)
        self.profile.signInClicked.connect(lambda: self._emit(self.signInClicked))
        self.profile.importClicked.connect(lambda: self._emit(self.addClicked))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(2)
        layout.addWidget(self.profile)
        others = [info for info in infos if account is None or info.uid != account.uid]
        found = passports.unclaimed([info.uid for info in infos]) if passports is not None else ()
        self.rows = []
        if others or found:
            layout.addWidget(Divider(self))
            head = QHBoxLayout()
            head.setContentsMargins(10, 6, 10, 2)
            head.addWidget(secondary(CaptionLabel(tr("切换账号") if others else tr("米游社中找到的角色"), self)))
            head.addStretch(1)
            if infos and not model.unsupported_reason():
                head.addWidget(secondary(CaptionLabel(tr("轮流运行：开") if active else tr("轮流运行：关"), self)))
            layout.addLayout(head)
            rows = QWidget(self)
            rows.setObjectName("view")
            rows.setStyleSheet("#view{background: transparent}")
            column = QVBoxLayout(rows)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(2)
            for info in others:
                kind = info.status.kind if active else ("expired" if info.login == "expired" else
                                                         "no_login" if info.login == "missing" else "idle")
                text = info.status.text if active else {"expired": tr("登录已过期"),
                                                        "no_login": tr("未保存登录信息")}.get(kind, "")
                row = _Row(rows, info=info, status=(kind, text) if kind in PROBLEMS else None)
                row.clicked.connect(lambda _=False, uid=info.uid: self._emit(self.accountClicked, uid))
                column.addWidget(row)
                self.rows.append(row)
            for passport, role in found:
                row = _Row(rows, role=role)
                server = "global" if passport.server == "global" else "cn"
                row.clicked.connect(lambda _=False, r=role, s=server: self._emit(
                    self.roleAddClicked, r.game_uid, s, r.nickname if r.nickname != "因缘师" else ""))
                column.addWidget(row)
                self.rows.append(row)
            if len(self.rows) > MAX_ROWS:
                scroll = ScrollArea(self)
                scroll.setWidgetResizable(True)
                scroll.enableTransparentBackground()
                scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                scroll.setWidget(rows)
                scroll.setFixedHeight(MAX_ROWS * 54)
                layout.addWidget(scroll)
            else:
                layout.addWidget(rows)
        if account is not None or (passports is not None and passports.primary() is not None):
            layout.addWidget(Divider(self))
            if passports is not None and passports.primary() is None:
                sign_in = _Row(self, text=tr("登录米游社 / HoYoLAB"), hint=tr("显示头像并查找角色"), icon=FluentIcon.PEOPLE)
                sign_in.clicked.connect(lambda: self._emit(self.signInClicked))
                layout.addWidget(sign_in)
            add = _Row(self, text=tr("从游戏导入账号"), hint=tr("从游戏当前登录导入"), icon=FluentIcon.GAME)
            add.clicked.connect(lambda: self._emit(self.addClicked))
            layout.addWidget(add)
            manage = _Row(self, text=tr("管理账号"), icon=FluentIcon.PEOPLE)
            manage.clicked.connect(lambda: self._emit(self.manageClicked))
            layout.addWidget(manage)
        self.setFixedWidth(WIDTH)
        self.flyout = None

    def _emit(self, signal, *args):
        if self.flyout is not None:
            self.flyout.close()
        signal.emit(*args)

    def open(self, target):
        """Beside the sidebar avatar, growing upward: its bottom lines up with the avatar's bottom."""
        window = target.window()
        self.flyout = Flyout.make(self, None, window)
        flyout = self.flyout
        flyout.show()
        margins = flyout.layout().contentsMargins()
        corner = target.mapToGlobal(QPoint(target.width(), target.height()))
        height = flyout.sizeHint().height()
        top = window.mapToGlobal(QPoint(0, 0)).y() + 8
        y = max(top, corner.y() - height + margins.bottom())
        flyout.exec(QPoint(corner.x() - 8, y), FlyoutAnimationType.SLIDE_RIGHT)
        return flyout
