"""账号页右侧：所选账号的资料卡（含米游社关联）、登录、任务方案（含最近 7 天）和收起的「更多设置」。"""
from datetime import datetime

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QToolTip, QVBoxLayout, QWidget
from qfluentwidgets import (Action, BodyLabel, CaptionLabel, ComboBox, FluentIcon, IconWidget, PushButton, RoundMenu,
                            SegmentedWidget, SimpleCardWidget, StrongBodyLabel, TransparentToolButton)

from app.overview.style import format_when
from app.overview.widgets import ElidedLabel, LinkButton, Pill
from app.pages import style
from app.pages.common import Divider, NoticeStrip, bare_switch, icon_of, popup_menu, secondary
from module.localization import tr
from .account_list import server_text
from .avatar import Avatar, linked

DAY = {"success": ("success", "check"), "partial": ("warning", "alert"), "failed": ("error", "cross"),
       "stopped": ("neutral", "dash"), "none": ("neutral", "dash")}


class Row(QWidget):
    """一行设置：标题、说明和右侧的控件。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.titleLabel = BodyLabel(self)
        self.descriptionLabel = secondary(CaptionLabel(self))
        self.descriptionLabel.setWordWrap(True)
        column = QVBoxLayout()
        column.setSpacing(2)
        column.addStretch(1)
        column.addWidget(self.titleLabel)
        column.addWidget(self.descriptionLabel)
        column.addStretch(1)
        self.trailing = QHBoxLayout()
        self.trailing.setSpacing(10)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 11, 16, 11)
        layout.setSpacing(16)
        layout.addLayout(column, 1)
        layout.addLayout(self.trailing)
        self.setMinimumHeight(58)

    def setTexts(self, title, description):
        self.titleLabel.setText(title)
        self.descriptionLabel.setText(description)
        self.descriptionLabel.setVisible(bool(description))

    def addTrailing(self, widget):
        widget.setParent(self)
        self.trailing.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
        return widget


class Group(QWidget):
    """小标题加一张卡片。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.titleLabel = StrongBodyLabel(self)
        self.card = SimpleCardWidget(self)
        self.card.setBorderRadius(8)
        self.rows = QVBoxLayout(self.card)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(0)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self.titleLabel)
        layout.addWidget(self.card)

    def addRow(self, widget):
        if self.rows.count():
            self.rows.addWidget(Divider(self.card))
        self.rows.addWidget(widget)
        return widget


class MiyousheChip(QWidget):
    """「(头像) 米游社 · 昵称 · 更改」，或没有关联时「未关联米游社 · 关联」。"""
    clicked = Signal(QPoint)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.avatar = Avatar(20, self)
        self.label = BodyLabel(self)
        self.label.setFont(style.font(13))
        self.button = LinkButton("", self, size=13)
        self.button.clicked.connect(lambda: self.clicked.emit(self.button.mapToGlobal(self.button.rect().bottomLeft())))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 12, 4)
        layout.setSpacing(8)
        layout.addWidget(self.avatar)
        layout.addWidget(self.label)
        layout.addWidget(self.button)

    def setLink(self, link, *, signed_in):
        if link is not None:
            self.avatar.setAccount(0, link.nickname or tr("因缘师"), pixmap=link.photo)
            self.avatar.show()
            text = tr("米游社 · {name}").format(name=link.nickname or tr("米游社用户"))
            if link.expired:
                text += " · " + tr("登录已失效")
            self.label.setText(text)
            self.button.setText(tr("更改"))
        else:
            self.avatar.hide()
            self.label.setText(tr("未关联米游社") if signed_in else tr("未登录米游社"))
            self.button.setText(tr("关联") if signed_in else tr("登录"))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(style.inset_fill())
        rect = QRectF(self.rect())
        painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)


class HeaderCard(SimpleCardWidget):
    """The selected account's profile card: avatar, name, server · UID · level, its Miyoushe link and actions."""
    renameClicked = Signal()
    switchClicked = Signal()
    runClicked = Signal()
    rotateToggled = Signal(bool)
    folderClicked = Signal()
    deleteClicked = Signal()
    miyousheClicked = Signal(QPoint)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setBorderRadius(8)
        self.avatar = Avatar(76, self)
        self.nameLabel = ElidedLabel(self, size=22)
        self.nameLabel.setFont(style.strong(22))
        self.renameButton = TransparentToolButton(FluentIcon.EDIT, self)
        self.renameButton.setFixedSize(28, 28)
        self.renameButton.clicked.connect(self.renameClicked)
        self.lineLabel = secondary(ElidedLabel(self, size=14))
        self.chip = MiyousheChip(self)
        self.chip.clicked.connect(self.miyousheClicked)
        self.switchButton = PushButton(self)
        self.switchButton.clicked.connect(self.switchClicked)
        self.runButton = PushButton(self)
        self.runButton.setIcon(FluentIcon.PLAY)
        self.runButton.clicked.connect(self.runClicked)
        self.moreButton = TransparentToolButton(FluentIcon.MORE, self)
        self.moreButton.setFixedSize(32, 32)
        self.moreButton.clicked.connect(self._openMenu)
        self._active = False
        self._rotate = False
        name = QHBoxLayout()
        name.setSpacing(4)
        name.addWidget(self.nameLabel)
        name.addWidget(self.renameButton)
        name.addStretch(1)
        chip = QHBoxLayout()
        chip.addWidget(self.chip)
        chip.addStretch(1)
        column = QVBoxLayout()
        column.setSpacing(6)
        column.addLayout(name)
        column.addWidget(self.lineLabel)
        column.addSpacing(2)
        column.addLayout(chip)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        self.buttons.addWidget(self.switchButton)
        self.buttons.addWidget(self.runButton)
        self.buttons.addWidget(self.moreButton)
        buttons = QVBoxLayout()
        buttons.addLayout(self.buttons)
        buttons.addStretch(1)
        top = QHBoxLayout()
        top.setSpacing(18)
        top.addWidget(self.avatar, 0, Qt.AlignmentFlag.AlignTop)
        top.addLayout(column, 1)
        top.addLayout(buttons)
        self.setLayout(top)
        top.setContentsMargins(20, 18, 16, 18)

    def setAccount(self, info, *, active, current, busy, signed_in=False, switching=True):
        """active：多账号生效；current：正在使用的账号；busy：有任务在运行；signed_in：有米游社登录；
        switching：有其他账号可以切换（只有一个账号时不显示切换按钮）。"""
        self._active, self._rotate = active, info.rotate
        link = linked(info.uid, info.server)
        self.avatar.setAccount(info.color, info.name, pixmap=link.photo if link else None)
        self.nameLabel.setFullText(info.name)
        parts = [server_text(info.server)]
        if link is not None and link.region_name:
            parts.append(link.region_name)
        parts.append(f"UID {info.masked}")
        if link is not None and link.level:
            parts.append(f"Lv.{link.level}")
        self.lineLabel.setFullText(" · ".join(filter(None, parts)))
        self.chip.setLink(link, signed_in=signed_in)
        if active:
            self.switchButton.setIcon(FluentIcon.ACCEPT if current else FluentIcon.PEOPLE)
            self.switchButton.setText(tr("正在使用") if current else tr("切换到此账号"))
            self.switchButton.setEnabled(not current)
            self.switchButton.setToolTip(tr("任务页和总览将切换到此账号；若游戏未运行，同时切换游戏登录"))
        else:
            self.switchButton.setIcon(FluentIcon.ACCEPT if info.logged_in else FluentIcon.PEOPLE)
            self.switchButton.setText(tr("当前登录") if info.logged_in else tr("切换登录"))
            self.switchButton.setEnabled(not info.logged_in and info.login != "missing")
            self.switchButton.setToolTip(tr("将此账号的登录信息写入游戏，需先退出游戏"))
        self.switchButton.setVisible(active or switching)
        self.runButton.setVisible(active)
        self.runButton.setText(tr("只运行此账号"))
        self.runButton.setEnabled(not busy)

    def _openMenu(self):
        menu = RoundMenu(parent=self)
        if self._active:
            text = tr("不参与轮流") if self._rotate else tr("参与轮流")
            menu.addAction(Action(FluentIcon.SYNC, text, triggered=lambda: self.rotateToggled.emit(not self._rotate)))
        menu.addAction(Action(FluentIcon.FOLDER, tr("打开账号文件夹"), triggered=lambda: self.folderClicked.emit()))
        menu.addSeparator()
        menu.addAction(Action(FluentIcon.DELETE, tr("删除账号…"), triggered=lambda: self.deleteClicked.emit()))
        popup_menu(self, menu, self.moreButton.mapToGlobal(self.moreButton.rect().bottomLeft()))


class LoginRows(QWidget):
    """The saved game login (written back to switch the client to this account) and the saved password
    (typed in when that login has expired). Shown in the 切换账号 card when switching matters, else inside
    更多设置 (PLAN.md, M5 step 1: Miyoushe first, the game login as an optional switching aid)."""
    saveClicked = Signal()
    credentialsClicked = Signal()
    clearCredentialsClicked = Signal()
    autoLoginToggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        rows = QVBoxLayout(self)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        self.snapshotRow = Row(self)
        rows.addWidget(self.snapshotRow)
        rows.addWidget(Divider(self))
        self.saveButton = self.snapshotRow.addTrailing(PushButton(self))
        self.saveButton.setIcon(FluentIcon.SYNC)
        self.saveButton.clicked.connect(self.saveClicked)
        self.credentialsRow = Row(self)
        rows.addWidget(self.credentialsRow)
        self.credentialsPill = self.credentialsRow.addTrailing(Pill(self))
        self.credentialsButton = self.credentialsRow.addTrailing(LinkButton("", self, size=13))
        self.credentialsButton.clicked.connect(self._openCredentials)
        self.autoSwitch = self.credentialsRow.addTrailing(bare_switch(self))
        self.autoSwitch.checkedChanged.connect(self.autoLoginToggled)
        self._saved = False

    def _openCredentials(self):
        if not self._saved:
            self.credentialsClicked.emit()
            return
        menu = RoundMenu(parent=self)
        menu.addAction(Action(FluentIcon.EDIT, tr("重新填写…"), triggered=lambda: self.credentialsClicked.emit()))
        menu.addAction(Action(FluentIcon.DELETE, tr("清除保存的密码"), triggered=lambda: self.clearCredentialsClicked.emit()))
        popup_menu(self, menu, self.credentialsButton.mapToGlobal(self.credentialsButton.rect().bottomLeft()))

    def setAccount(self, info, *, active, now=None):
        now = now or datetime.now()
        if info.login == "missing":
            text = tr("切换账号时需要用到。请在游戏中登录此账号，进入游戏后点击「保存」。")
        elif info.login == "expired":
            text = tr("登录信息已过期。请在游戏中重新登录此账号，进入游戏后点击「重新保存」。")
        else:
            saved = format_when(info.saved_at, now) if info.saved_at else tr("时间未知")
            text = tr("切换账号时写入游戏的登录信息 · 上次保存于 {time}").format(time=saved)
            if active:
                text += tr("，运行结束后自动更新")
        self.snapshotRow.setTexts(tr("游戏登录信息"), text)
        self.saveButton.setText(tr("保存") if info.login == "missing" else tr("重新保存"))
        self._saved = info.credentials == "saved"
        self.credentialsRow.setTexts(tr("登录过期时自动填写账号密码"),
                                     tr("使用 Windows 加密保存在本机，仅当前 Windows 用户可以解密"))
        states = {"saved": ("success", tr("已保存")), "unreadable": ("warning", tr("需要重新保存")), "none": ("neutral", "")}
        kind, text = states.get(info.credentials, states["none"])
        self.credentialsPill.setVisible(bool(text))
        self.credentialsPill.setPill(text, kind)
        self.credentialsButton.setText(tr("修改") if self._saved else tr("填写账号密码"))
        self.autoSwitch.blockSignals(True)
        self.autoSwitch.setChecked(bool(info.auto_login and self._saved))
        self.autoSwitch.blockSignals(False)
        self.autoSwitch.setVisible(self._saved)
        self.autoSwitch.setAccessibleName(tr("登录过期时自动填写账号密码"))


class LoginGroup(Group):
    """「切换账号」: the login rows in their own card, for when there's more than one account to switch."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.loginRows = LoginRows(self.card)
        self.rows.addWidget(self.loginRows)

    def setAccount(self, info, *, active, now=None):
        self.titleLabel.setText(tr("切换账号"))
        self.loginRows.setAccount(info, active=active, now=now)


class _ClickArea(QWidget):
    clicked = Signal()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class MoreGroup(SimpleCardWidget):
    """「更多设置」：游戏客户端和每日刷新（国际服可选服务器），默认收起。"""
    pathClicked = Signal()
    pathCleared = Signal()
    regionChanged = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setBorderRadius(8)
        self.head = _ClickArea(self)
        self.head.setCursor(Qt.CursorShape.PointingHandCursor)
        self.head.clicked.connect(lambda: self.setExpanded(not self.expanded))
        self.iconWidget = IconWidget(FluentIcon.SETTING, self.head)
        self.iconWidget.setFixedSize(16, 16)
        self.titleLabel = BodyLabel(self.head)
        self.summaryLabel = secondary(CaptionLabel(self.head))
        self.arrow = IconWidget(FluentIcon.ARROW_DOWN, self.head)
        self.arrow.setFixedSize(12, 12)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(self.titleLabel)
        texts.addWidget(self.summaryLabel)
        head = QHBoxLayout(self.head)
        head.setContentsMargins(18, 11, 18, 11)
        head.setSpacing(14)
        head.addWidget(self.iconWidget)
        head.addLayout(texts, 1)
        head.addWidget(self.arrow)
        self.body = QWidget(self)
        rows = QVBoxLayout(self.body)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        self.loginDivider = Divider(self.body)
        self.loginRows = LoginRows(self.body)   # Here while there's nothing to switch between.
        rows.addWidget(self.loginDivider)
        rows.addWidget(self.loginRows)
        self.clientRow = Row(self.body)
        self.clearPathButton = self.clientRow.addTrailing(LinkButton("", self, size=13))
        self.clearPathButton.clicked.connect(self.pathCleared)
        self.pathButton = self.clientRow.addTrailing(PushButton(self))
        self.pathButton.clicked.connect(self.pathClicked)
        self.regionRow = Row(self.body)
        self.regionCombo = self.regionRow.addTrailing(ComboBox(self))
        self.regionCombo.setMinimumWidth(150)
        self.regionCombo.currentIndexChanged.connect(self._regionChanged)
        for widget in (Divider(self.body), self.clientRow, Divider(self.body), self.regionRow):
            rows.addWidget(widget)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.head)
        layout.addWidget(self.body)
        self.setExpanded(False)

    def setExpanded(self, expanded):
        self.expanded = bool(expanded)
        self.body.setVisible(self.expanded)
        self.arrow.setIcon(FluentIcon.UP if expanded else FluentIcon.ARROW_DOWN)

    def _regionChanged(self, index):
        if index >= 0:
            self.regionChanged.emit(self.regionCombo.itemData(index))

    def setAccount(self, info, *, detected_region=None, switching=False, active=False):
        self.titleLabel.setText(tr("更多设置"))
        self.loginDivider.setVisible(not switching)
        self.loginRows.setVisible(not switching)
        if not switching:
            self.loginRows.setAccount(info, active=active)
        from module import game_day
        reset = game_day.local_reset(info.reset_region).strftime("%H:%M")
        client = tr("自定义游戏客户端") if info.game_path else tr("默认游戏客户端")
        summary = tr("{client} · 每日 {time} 刷新").format(client=client, time=reset)
        if not switching:
            summary = tr("游戏登录信息") + " · " + summary
        self.summaryLabel.setText(summary)
        if info.status.kind == "need_path":
            self.setExpanded(True)  # This account can't run until its client is chosen.
        own = bool(info.game_path)
        text = info.game_path if own else tr("使用「运行方式」中设置的游戏路径")
        if info.status.kind == "need_path":
            text = tr("此账号属于{server}，与「运行方式」中的游戏客户端不同，需要单独指定。").format(server=server_text(info.server))
        self.clientRow.setTexts(tr("游戏客户端"), text)
        self.clientRow.descriptionLabel.setToolTip(info.game_path if own else "")
        self.clearPathButton.setText(tr("恢复默认"))
        self.clearPathButton.setVisible(own)
        self.pathButton.setText(tr("选择…"))
        # Every server resets at 4:00 of its own time; 国际服 has regions, read from the HoYoLAB role when
        # this account has one there, else picked here (or in Settings for every account).
        names = game_day.region_names()
        text = game_day.describe(info.reset_region)
        if info.server == "global" and info.region is None:
            text += " · " + (tr("已按 HoYoLAB 角色识别") if detected_region else tr("跟随设置中的国际服服务器"))
        self.regionRow.setTexts(tr("游戏每日刷新"), text)
        self.regionCombo.setVisible(info.server == "global")
        self.regionCombo.blockSignals(True)
        self.regionCombo.clear()
        self.regionCombo.addItem(tr("自动（{server}）").format(
            server=names[detected_region or info.reset_region]) if info.region is None else tr("自动"), userData=None)
        for region in game_day.GLOBAL_REGIONS:
            self.regionCombo.addItem(names[region], userData=region)
        self.regionCombo.setCurrentIndex(0 if info.region is None else max(0, self.regionCombo.findData(info.region)))
        self.regionCombo.blockSignals(False)


class DiffRow(QWidget):
    restoreClicked = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.diff = None
        self.iconWidget = IconWidget(self)
        self.iconWidget.setFixedSize(16, 16)
        self.titleLabel = StrongBodyLabel(self)
        self.valueLabel = ElidedLabel(self, size=13)
        self.sharedLabel = secondary(ElidedLabel(self, size=12))
        self.restoreButton = LinkButton("", self, size=13)
        self.restoreButton.clicked.connect(lambda: self.restoreClicked.emit(self.diff))
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(self.titleLabel)
        head.addWidget(self.valueLabel, 1)
        column = QVBoxLayout()
        column.setSpacing(1)
        column.addLayout(head)
        column.addWidget(self.sharedLabel)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(12)
        layout.addWidget(self.iconWidget)
        layout.addLayout(column, 1)
        layout.addWidget(self.restoreButton)

    def setDiff(self, diff):
        self.diff = diff
        self.iconWidget.setIcon(icon_of(diff.icon))
        self.titleLabel.setText(f"{diff.page_title} · {diff.title}" if diff.page_title else diff.title)
        self.valueLabel.setFullText(diff.value_text)
        self.sharedLabel.setFullText(tr("共享方案：{value}").format(value=diff.shared_text))
        self.restoreButton.setText(tr("恢复为共享设置"))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(style.inset_fill())
        painter.drawRoundedRect(QRectF(self.rect()), 6, 6)


class WeekStrip(QWidget):
    """最近 7 天，每天一个结果，点击查看当天的运行。"""
    dayClicked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(62)
        self.setMouseTracking(True)
        self._days = ()

    def setDays(self, days):
        self._days = tuple(days)
        self.update()

    def _cell(self, index):
        width = self.width() / max(1, len(self._days))
        return QRectF(index * width, 0, width, self.height())

    def _at(self, position):
        for index, day in enumerate(self._days):
            if self._cell(index).contains(QPointF(position)):
                return day
        return None

    def mouseMoveEvent(self, event):
        day = self._at(event.position())
        clickable = day is not None and bool(day.run_id)
        self.setCursor(Qt.CursorShape.PointingHandCursor if clickable else Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, event):
        day = self._at(event.position())
        if event.button() == Qt.MouseButton.LeftButton and day is not None and day.run_id:
            self.dayClicked.emit(day.run_id)

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip:
            day = self._at(event.pos())
            if day is not None:
                texts = {"success": tr("成功"), "partial": tr("部分完成"), "failed": tr("失败"),
                         "stopped": tr("已停止"), "none": tr("未完整运行")}
                QToolTip.showText(event.globalPos(), f"{day.date:%m-%d} {texts.get(day.kind, '')}", self)
            return True
        return super().event(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        for index, day in enumerate(self._days):
            cell = self._cell(index)
            tone, mark = DAY.get(day.kind, DAY["none"])
            background, foreground = style.status_colors(tone)
            circle = QRectF(cell.center().x() - 14, 4, 28, 28)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(background)
            painter.drawEllipse(circle)
            style.glyph(painter, mark, circle.adjusted(7, 7, -7, -7), foreground, 1.6)
            painter.setPen(style.muted())
            painter.setFont(style.font(12))
            painter.drawText(QRectF(cell.left(), 38, cell.width(), 18), Qt.AlignmentFlag.AlignCenter,
                             tr("{day} 日").format(day=day.date.day))


class PlanGroup(Group):
    planChanged = Signal(str)
    restoreClicked = Signal(object)
    editClicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.modeRow = self.addRow(Row(self.card))
        self.segment = self.modeRow.addTrailing(SegmentedWidget(self))
        self.segment.addItem("shared", "")
        self.segment.addItem("independent", "")
        self.segment.currentItemChanged.connect(self._changed)
        self._syncing = False
        self.body = QWidget(self.card)
        self.list = QVBoxLayout(self.body)
        self.list.setContentsMargins(16, 0, 16, 0)
        self.list.setSpacing(6)
        self.emptyLabel = secondary(CaptionLabel(self.body))
        self.emptyLabel.setWordWrap(True)
        self.list.addWidget(self.emptyLabel)
        self.diffRows = []
        self.rows.addWidget(self.body)
        self.weekRow = self.addRow(Row(self.card))
        self.strip = self.weekRow.addTrailing(WeekStrip(self))
        self.strip.setFixedWidth(7 * 46)
        self.editButton = PushButton(self.card)
        self.editButton.clicked.connect(self.editClicked)
        footer = QHBoxLayout()
        footer.setContentsMargins(16, 4, 16, 14)
        footer.addStretch(1)
        footer.addWidget(self.editButton)
        self.rows.addLayout(footer)

    def _changed(self, key):
        if not self._syncing:
            self.planChanged.emit(key)

    def setAccount(self, info, diffs):
        self.weekRow.setTexts(tr("最近 7 天"), tr("点击日期查看当天的运行记录"))
        self.strip.setDays(info.week)
        independent = info.plan == "independent"
        self.titleLabel.setText(tr("任务方案"))
        self.modeRow.setTexts(tr("使用的任务设置"),
                              tr("独立方案基于共享方案，只保存与共享方案不同的设置；共享方案更新时，未单独修改的项目会同步更新"))
        self._syncing = True
        self.segment.items["shared"].setText(tr("共享方案"))
        self.segment.items["independent"].setText(tr("独立方案"))
        self.segment.setCurrentItem(info.plan if info.plan in self.segment.items else "shared")
        self._syncing = False
        shown = list(diffs) if independent else []
        while len(self.diffRows) > len(shown):
            row = self.diffRows.pop()
            row.hide()
            row.deleteLater()
        while len(self.diffRows) < len(shown):
            row = DiffRow(self.body)
            row.restoreClicked.connect(self.restoreClicked)
            self.list.addWidget(row)
            self.diffRows.append(row)
        for row, diff in zip(self.diffRows, shown):
            row.setDiff(diff)
        if not independent and diffs:
            text = tr("此账号有 {count} 项独立设置，切回独立方案后将恢复。").format(count=len(diffs))
        elif independent and not shown:
            text = tr("暂无与共享方案不同的设置。在任务页修改的内容仅对此账号生效。")
        else:
            text = ""
        self.emptyLabel.setText(text)
        self.emptyLabel.setVisible(bool(text))
        self.editButton.setText(tr("编辑此账号的任务") + " ›")


class AccountDetail(QWidget):
    """The selected game account. It doesn't scroll by itself: the Accounts page scrolls as a whole."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.view = self
        self.header = HeaderCard(self.view)
        self.problem = NoticeStrip(self.view, kind="error")
        self.problem.hide()
        self.login = LoginGroup(self.view)
        self.plan = PlanGroup(self.view)
        self.more = MoreGroup(self.view)
        layout = QVBoxLayout(self.view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        for widget in (self.header, self.problem, self.login, self.plan, self.more):
            layout.addWidget(widget)
        layout.addStretch(1)

    def setAccount(self, info, *, active, current, busy, diffs, detected_region=None, signed_in=False,
                   switching=None):
        """switching: there's more than one account to switch between (or rotation is on), so the saved
        game login gets its own 切换账号 card; otherwise it waits in 更多设置."""
        switching = active if switching is None else switching
        self.header.setAccount(info, active=active, current=current, busy=busy, signed_in=signed_in,
                               switching=switching)
        failed = active and info.status.kind in ("failed", "partial") and bool(info.status.reason)
        self.problem.setKind("error" if info.status.kind == "failed" else "warning")
        self.problem.setText(info.status.reason if failed else "")
        self.problem.setVisible(bool(failed))
        self.login.setVisible(switching)
        if switching:
            self.login.setAccount(info, active=active)
        self.more.setAccount(info, detected_region=detected_region, switching=switching, active=active)
        self.plan.setVisible(active)
        if active:
            self.plan.setAccount(info, diffs)
