"""抽卡记录 until Nexus Anima has a way to read gacha history (PLAN.md, spike S3).

In the CN beta the history is an in-game screen fed over the game server's connection: there is no
web page and no link to read it from, unlike Star Rail. M7A's warp-record page stays in the codebase
for M5 and comes back once the official release offers a web history page or an account API.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from qfluentwidgets import BodyLabel, SimpleCardWidget, StrongBodyLabel, TitleLabel

from app.common.design_tokens import PAGE_MARGIN
from app.common.mascot import Mascot, load_mascot
from app.pages.common import secondary
from module.localization import tr

MASCOT_HEIGHT = 200


class GachaPlaceholder(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.setObjectName("warpInterface")
        self.titleLabel = TitleLabel(self)
        self.card = SimpleCardWidget(self)
        self.mascot = QLabel(self.card)
        self.heading = StrongBodyLabel(self.card)
        self.body = secondary(BodyLabel(self.card))
        self.body.setWordWrap(True)
        self.planned = secondary(BodyLabel(self.card))
        self.planned.setWordWrap(True)

        text = QVBoxLayout()
        text.setSpacing(8)
        text.addWidget(self.heading)
        text.addWidget(self.body)
        text.addWidget(self.planned)
        text.addStretch(1)
        row = QHBoxLayout(self.card)
        row.setContentsMargins(24, 20, 24, 20)
        row.setSpacing(24)
        row.addWidget(self.mascot, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addLayout(text, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(PAGE_MARGIN, 20, PAGE_MARGIN, 28)
        layout.setSpacing(16)
        layout.addWidget(self.titleLabel)
        layout.addWidget(self.card)
        layout.addStretch(1)
        self.retranslateUi()

    def retranslateUi(self):
        self.titleLabel.setText(tr("抽卡记录"))
        self.heading.setText(tr("游戏正式上线后提供"))
        self.body.setText(tr("测试版的抽卡记录直接显示在游戏内，没有可以读取的网页链接，所以暂时无法像星穹铁道那样从游戏更新记录。"))
        self.planned.setText(tr("正式版提供网页记录或米游社接口后，这里会支持从游戏更新记录、统计保底，以及 UIGF 格式导入和导出。"))

    def showEvent(self, event):
        super().showEvent(event)
        ratio = self.devicePixelRatioF()
        self.mascot.setPixmap(load_mascot(Mascot.SEARCH, MASCOT_HEIGHT, ratio))
