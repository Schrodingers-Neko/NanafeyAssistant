"""Characters Miyoushe found with no saved account yet: a faded row each, with 「添加为游戏账号」.

Adding one saves an account record straight away; its game login still has to be saved once in the game
(ticket login doesn't sign the beta client in, PLAN.md S7), and the account says so.
"""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import CaptionLabel, PushButton, StrongBodyLabel

from app.pages import style
from app.pages.common import secondary
from module.accounts.store import masked_uid
from module.localization import tr
from .avatar import paint_ghost


class _Ghost(QWidget):
    def __init__(self, size, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, event):
        paint_ghost(QPainter(self), QRectF(self.rect()))


class FoundRow(QWidget):
    addClicked = Signal(str, str, str)   # uid, server, name

    def __init__(self, passport, role, parent=None, *, avatar=34):
        super().__init__(parent)
        self.role = role
        server = "global" if passport.server == "global" else "cn"
        title = " · ".join(filter(None, (role.region_name or role.region, f"Lv.{role.level}" if role.level else "")))
        self.nameLabel = StrongBodyLabel(title, self)
        self.nameLabel.setStyleSheet(f"color: {style.muted().name()};")
        self.lineLabel = secondary(CaptionLabel(tr("来自米游社 · UID {uid}").format(uid=masked_uid(role.game_uid)), self))
        self.addButton = PushButton(tr("添加为游戏账号"), self)
        self.addButton.setFixedHeight(28)
        name = role.nickname if role.nickname and role.nickname != "因缘师" else ""
        self.addButton.clicked.connect(lambda: self.addClicked.emit(role.game_uid, server, name))
        self.addButton.setToolTip(tr("添加为游戏账号。如需切换到该账号，请先在游戏中登录，再保存登录信息"))
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(self.nameLabel)
        text.addWidget(self.lineLabel)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 7, 14, 7)
        row.setSpacing(12)
        row.addWidget(_Ghost(avatar, self), 0, Qt.AlignmentFlag.AlignVCenter)
        row.addLayout(text, 1)
        row.addWidget(self.addButton, 0, Qt.AlignmentFlag.AlignVCenter)


class FoundRoles(QWidget):
    addClicked = Signal(str, str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.layout_.setSpacing(0)

    def setRoles(self, found):
        """found: (passport, role) pairs from PassportModel.unclaimed()."""
        for row in self.rows:
            self.layout_.removeWidget(row)
            row.hide()  # deleteLater waits for the event loop; until then it would still paint.
            row.deleteLater()
        self.rows = []
        for passport, role in found:
            row = FoundRow(passport, role, self)
            row.addClicked.connect(self.addClicked)
            self.layout_.addWidget(row)
            self.rows.append(row)
        self.setVisible(bool(self.rows))
