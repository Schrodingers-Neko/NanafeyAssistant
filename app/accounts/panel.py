"""账号页下半部分「游戏账号」：标题旁是多账号轮流开关，下面左边是账号列表，右边是选中账号的详情。

米游社 / HoYoLAB 登录在它上面（passport_card.PassportSection）。
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import BodyLabel, CaptionLabel, SimpleCardWidget, StrongBodyLabel

from app.overview.widgets import LinkButton
from app.pages import style
from app.pages.common import NoticeStrip, bare_switch, secondary
from module.localization import tr
from .account_list import ROW_HEIGHT, AccountList

LIST_WIDTH = 356
MAX_VISIBLE_ROWS = 6


class AccountPanel(QWidget):
    toggled = Signal(bool)
    addClicked = Signal()       # No game account yet: import the game's current login

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sectionLabel = StrongBodyLabel(self)
        self.sectionLabel.setFont(style.strong(16))
        self.descriptionLabel = secondary(CaptionLabel(self))
        self.descriptionLabel.setWordWrap(True)
        self.titleLabel = BodyLabel(self)
        self.switch = bare_switch(self)
        self.switch.checkedChanged.connect(self.toggled)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(self.sectionLabel)
        texts.addWidget(self.descriptionLabel)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(10)
        head.addLayout(texts, 1)
        head.addWidget(self.titleLabel, 0, Qt.AlignmentFlag.AlignVCenter)
        head.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignVCenter)
        self.notice = NoticeStrip(self, kind="info")
        self.notice.hide()
        # The list, in its own card on the left.
        self.listCard = SimpleCardWidget(self)
        self.listCard.setBorderRadius(8)
        self.listCard.setFixedWidth(LIST_WIDTH)
        self.orderLabel = secondary(CaptionLabel(self.listCard))
        self.list = AccountList(self.listCard)
        cardLayout = QVBoxLayout(self.listCard)
        cardLayout.setContentsMargins(0, 8, 0, 8)
        cardLayout.setSpacing(4)
        self.orderLabel.setContentsMargins(14, 0, 14, 0)
        cardLayout.addWidget(self.orderLabel)
        cardLayout.addWidget(self.list)
        # No game account yet (signed in to Miyoushe, nothing added): say how to get one.
        self.emptyCard = SimpleCardWidget(self)
        self.emptyCard.setBorderRadius(8)
        self.emptyLabel = secondary(BodyLabel(self.emptyCard))
        self.emptyLabel.setWordWrap(True)
        self.importButton = LinkButton("", self.emptyCard, size=13)
        self.importButton.clicked.connect(self.addClicked)
        emptyLayout = QVBoxLayout(self.emptyCard)
        emptyLayout.setContentsMargins(18, 14, 18, 14)
        emptyLayout.setSpacing(6)
        emptyLayout.addWidget(self.emptyLabel)
        emptyLayout.addWidget(self.importButton, 0, Qt.AlignmentFlag.AlignLeft)
        self.emptyCard.hide()
        self.columns = QHBoxLayout()
        self.columns.setContentsMargins(0, 0, 0, 0)
        self.columns.setSpacing(16)
        self.columns.addWidget(self.listCard, 0, Qt.AlignmentFlag.AlignTop)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(head)
        layout.addWidget(self.notice)
        layout.addWidget(self.emptyCard)
        layout.addLayout(self.columns)
        self.detail = None
        self._active = False
        self.retranslateUi()

    def setDetail(self, detail):
        """The selected account's detail, to the right of the list."""
        self.detail = detail
        self.columns.addWidget(detail, 1)

    def retranslateUi(self):
        self.sectionLabel.setText(tr("游戏账号"))
        self.orderLabel.setText(tr("拖动可调整轮流顺序"))
        self.titleLabel.setText(tr("多账号轮流运行"))
        self.switch.setAccessibleName(tr("多账号轮流运行"))
        self.emptyLabel.setText(tr("暂无游戏账号。可将上方米游社找到的角色添加为游戏账号，或从游戏当前登录导入。"))
        self.importButton.setText(tr("从游戏当前登录导入"))
        self._describe()

    def _describe(self):
        self.descriptionLabel.setText(tr("定时运行时按列表顺序依次切换账号") if self._active
                                      else tr("开启多账号轮流后，定时运行将依次运行每个账号"))

    def fitList(self):
        """The list is as tall as its rows (up to a few, then it scrolls)."""
        rows = min(self.list.count(), MAX_VISIBLE_ROWS)
        self.list.setFixedHeight(rows * ROW_HEIGHT + (2 if rows else 0))
        has = rows > 0
        self.listCard.setVisible(has)
        self.emptyCard.setVisible(not has)
        if self.detail is not None:
            self.detail.setVisible(has)

    def setState(self, *, enabled, reason):
        """enabled：总开关；reason：不能用多账号的原因，空串表示可以用。"""
        self.switch.blockSignals(True)
        self.switch.setChecked(enabled)
        self.switch.blockSignals(False)
        self.switch.setEnabled(not reason or enabled)
        self.notice.setKind("info")
        self.notice.setText(reason)
        self.notice.setVisible(bool(reason))
        self._active = enabled and not reason
        self.list.setMovable(self._active)
        self.orderLabel.setVisible(self._active and self.list.count() > 1)
        self._describe()
