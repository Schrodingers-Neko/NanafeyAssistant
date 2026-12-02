"""游戏数据: what Nanafey will read from the official release (PLAN.md, M5 step 2 and M6).

The CN beta has no daily note, record card or calculator API for Nexus Anima, so this page only says what's
coming. Each card becomes its own page once its data source exists.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget
from qfluentwidgets import BodyLabel, CaptionLabel, IconWidget, ScrollArea, SimpleCardWidget, StrongBodyLabel, TitleLabel
from qfluentwidgets import FluentIcon as FIF

from app.common.design_tokens import CARD_SPACING, PAGE_MARGIN
from app.common.mascot import Mascot, load_mascot
from app.pages.common import secondary
from module.localization import tr

MASCOT_HEIGHT = 120
FEATURES = {"daily_note": FIF.CALENDAR, "data_center": FIF.PIE_SINGLE, "calculator": FIF.CALORIES}


class FeatureCard(SimpleCardWidget):
    def __init__(self, icon, parent=None):
        super().__init__(parent)
        self.setBorderRadius(8)
        self.icon = IconWidget(icon, self)
        self.icon.setFixedSize(24, 24)
        self.titleLabel = StrongBodyLabel(self)
        self.pill = secondary(CaptionLabel(self))
        self.body = secondary(BodyLabel(self))
        self.body.setWordWrap(True)
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(self.icon)
        head.addWidget(self.titleLabel, 1)
        head.addWidget(self.pill)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)
        layout.addLayout(head)
        layout.addWidget(self.body)
        layout.addStretch(1)


class GameDataInterface(ScrollArea):
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.setObjectName("gameDataInterface")
        self.setWidgetResizable(True)
        self.enableTransparentBackground()
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view = QWidget()
        self.view.setObjectName("view")
        self.view.setStyleSheet("#view{background: transparent}")
        self.setWidget(self.view)

        self.titleLabel = TitleLabel(self.view)
        self.intro = SimpleCardWidget(self.view)
        self.mascot = QLabel(self.intro)
        self.heading = StrongBodyLabel(self.intro)
        self.note = secondary(BodyLabel(self.intro))
        self.note.setWordWrap(True)
        text = QVBoxLayout()
        text.setSpacing(6)
        text.addStretch(1)
        text.addWidget(self.heading)
        text.addWidget(self.note)
        text.addStretch(1)
        row = QHBoxLayout(self.intro)
        row.setContentsMargins(24, 16, 24, 16)
        row.setSpacing(20)
        row.addWidget(self.mascot, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addLayout(text, 1)

        self.cards = {key: FeatureCard(icon, self.view) for key, icon in FEATURES.items()}
        grid = QGridLayout()
        grid.setSpacing(CARD_SPACING)
        for index, card in enumerate(self.cards.values()):
            grid.addWidget(card, 0, index)
            grid.setColumnStretch(index, 1)

        layout = QVBoxLayout(self.view)
        layout.setContentsMargins(PAGE_MARGIN, 20, PAGE_MARGIN, 28)
        layout.setSpacing(16)
        layout.addWidget(self.titleLabel)
        layout.addWidget(self.intro)
        layout.addLayout(grid)
        layout.addStretch(1)
        self.retranslateUi()

    def retranslateUi(self):
        self.titleLabel.setText(tr("游戏数据"))
        self.heading.setText(tr("游戏正式上线后提供"))
        self.note.setText(tr("这些功能要用到《崩坏：因缘精灵》正式版在米游社 / HoYoLAB 上的数据，测试版还没有。上线后会在这里逐个开放。"))
        texts = {
            "daily_note": (tr("实时便笺"), tr("查看体力和每日进度，快满时提醒你")),
            "data_center": (tr("数据中心"), tr("查看米游社 / HoYoLAB 战绩里的角色和挑战记录")),
            "calculator": (tr("养成计算器"), tr("算出角色升级还差多少材料")),
        }
        for key, (title, body) in texts.items():
            card = self.cards[key]
            card.titleLabel.setText(title)
            card.body.setText(body)
            card.pill.setText(tr("即将推出"))

    def showEvent(self, event):
        super().showEvent(event)
        self.mascot.setPixmap(load_mascot(Mascot.LATER, MASCOT_HEIGHT, self.devicePixelRatioF()))
