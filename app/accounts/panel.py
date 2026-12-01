"""账号页左侧：游戏账号列表、米游社找到但还没添加的角色、米游社登录，底部是多账号轮流开关。"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout
from qfluentwidgets import CaptionLabel, FluentIcon, IconWidget, SimpleCardWidget, StrongBodyLabel

from app.pages.common import Divider, NoticeStrip, bare_switch, secondary
from module.localization import tr
from .account_list import ROW_HEIGHT, AccountList
from .found import FoundRoles
from .passport_card import PassportSection

MAX_VISIBLE_ROWS = 6


class AccountPanel(SimpleCardWidget):
    toggled = Signal(bool)

    def __init__(self, passports, parent=None):
        super().__init__(parent)
        self.setBorderRadius(8)
        self.sectionLabel = secondary(CaptionLabel(self))
        self.orderLabel = secondary(CaptionLabel(self))
        head = QHBoxLayout()
        head.setContentsMargins(14, 12, 14, 6)
        head.addWidget(self.sectionLabel)
        head.addStretch(1)
        head.addWidget(self.orderLabel)
        self.notice = NoticeStrip(self, kind="info")
        self.notice.hide()
        noticeRow = QHBoxLayout()
        noticeRow.setContentsMargins(12, 0, 12, 0)
        noticeRow.addWidget(self.notice)
        self.noticeRow = noticeRow
        self.list = AccountList(self)
        self.found = FoundRoles(self)
        self.found.hide()
        self.passports = PassportSection(passports, self)
        # The rotation switch, at the bottom: most people have one account and never need it.
        self.iconWidget = IconWidget(FluentIcon.SYNC, self)
        self.iconWidget.setFixedSize(16, 16)
        self.titleLabel = StrongBodyLabel(self)
        self.descriptionLabel = secondary(CaptionLabel(self))
        self.descriptionLabel.setWordWrap(True)
        self.switch = bare_switch(self)
        self.switch.checkedChanged.connect(self.toggled)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(self.titleLabel)
        texts.addWidget(self.descriptionLabel)
        foot = QHBoxLayout()
        foot.setContentsMargins(14, 10, 14, 12)
        foot.setSpacing(12)
        foot.addWidget(self.iconWidget, 0, Qt.AlignmentFlag.AlignVCenter)
        foot.addLayout(texts, 1)
        foot.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignVCenter)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(head)
        layout.addLayout(noticeRow)
        layout.addWidget(self.list)
        layout.addWidget(self.found)
        self.passportDivider = Divider(self)
        layout.addSpacing(6)
        layout.addWidget(self.passportDivider)
        layout.addWidget(self.passports)
        layout.addStretch(1)
        layout.addWidget(Divider(self))
        layout.addLayout(foot)
        self._active = False
        self.retranslateUi()

    def retranslateUi(self):
        self.sectionLabel.setText(tr("游戏账号"))
        self.orderLabel.setText(tr("拖动调整轮流顺序"))
        self.titleLabel.setText(tr("多账号轮流运行"))
        self.switch.setAccessibleName(tr("多账号轮流运行"))
        self._describe()
        self.passports.render()

    def _describe(self):
        self.descriptionLabel.setText(tr("定时运行时按上面的顺序依次切换账号") if self._active
                                      else tr("打开后，定时运行会依次运行每个账号"))

    def fitList(self):
        """The list is as tall as its rows (up to a few, then it scrolls), so what follows sits right under it."""
        rows = min(self.list.count(), MAX_VISIBLE_ROWS)
        self.list.setFixedHeight(rows * ROW_HEIGHT + (2 if rows else 0))
        self.list.setVisible(rows > 0)

    def setState(self, *, enabled, reason):
        """enabled：总开关；reason：不能用多账号的原因，空串表示可以用。"""
        self.switch.blockSignals(True)
        self.switch.setChecked(enabled)
        self.switch.blockSignals(False)
        self.switch.setEnabled(not reason or enabled)
        self.notice.setKind("info")
        self.notice.setText(reason)
        self.notice.setVisible(bool(reason))
        self.noticeRow.setContentsMargins(12, 0, 12, 8 if reason else 0)
        self._active = enabled and not reason
        self.list.setMovable(self._active)
        self.orderLabel.setVisible(self._active and self.list.count() > 1)
        self._describe()
