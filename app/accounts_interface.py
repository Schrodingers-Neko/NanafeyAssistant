"""账号：上面是米游社 / HoYoLAB 登录（头像、昵称、今天的签到、找到的角色），下面是游戏账号（列表和
选中账号的登录快照、任务方案，标题旁是多账号轮流开关）。整页一起滚动。

数据和操作来自 app.content.account_model.AccountModel 和 app.content.passport_model.PassportModel。
"""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget
from qfluentwidgets import (Action, DropDownPushButton, FluentIcon, InfoBar, PrimaryPushButton, RoundMenu, ScrollArea,
                            TitleLabel, TransparentToolButton, qconfig)

from app.content.account_model import AccountModel
from app.content.passport_model import model_for
from module.localization import tr
from module.logger import log
from .accounts.detail import AccountDetail
from .accounts.dialogs import (AddAccountDialog, ClearLoginDialog, CredentialsDialog, DeleteDialog, EnableDialog,
                               RenameDialog)
from .accounts.empty import EmptyAccounts
from .accounts.panel import AccountPanel
from .accounts.passport_card import PassportSection
from .pages.common import NoticeStrip, popup_menu, refresh_on_restore, shared, style_primary


class AccountsInterface(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("accountsInterface")
        self.window_ = parent
        self.model = shared(parent, "accountModel", lambda: AccountModel(parent))
        self.passports = model_for(parent)
        self._selected = None
        self.titleLabel = TitleLabel(self)
        self.addButton = DropDownPushButton(FluentIcon.ADD, "", self)
        self.addMenu = RoundMenu(parent=self)
        # Miyoushe first (PLAN.md, M5 step 1): the sign-in finds the characters; importing the game's
        # login is the other way in.
        self.addActions = [Action(FluentIcon.QRCODE, "", triggered=lambda: self.signInPassport()),
                           Action(FluentIcon.GLOBE, "", triggered=lambda: self.signInPassport("global")),
                           Action(FluentIcon.GAME, "", triggered=lambda: self.addAccount()),
                           Action(FluentIcon.FOLDER, "", triggered=lambda: self.addFromClient())]
        self.addMenu.addAction(self.addActions[0])
        self.addMenu.addAction(self.addActions[1])
        self.addMenu.addSeparator()
        self.addMenu.addAction(self.addActions[2])
        self.addMenu.addAction(self.addActions[3])
        self.addButton.setMenu(self.addMenu)
        self.moreButton = TransparentToolButton(FluentIcon.MORE, self)
        self.moreButton.setFixedSize(32, 32)
        self.moreButton.clicked.connect(self._openMoreMenu)
        self.runAllButton = PrimaryPushButton(FluentIcon.PLAY, "", self)
        self.runAllButton.clicked.connect(self.runAll)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 12, 0)
        head.setSpacing(8)
        head.addWidget(self.titleLabel)
        head.addStretch(1)
        head.addWidget(self.runAllButton)
        head.addWidget(self.addButton)
        head.addWidget(self.moreButton)
        self.empty = EmptyAccounts(self)
        self.empty.addClicked.connect(self.addAccount)
        self.empty.signInClicked.connect(self.signInPassport)
        self.empty.hoyolabClicked.connect(lambda: self.signInPassport("global"))
        self.empty.roleAddClicked.connect(self.addRole)
        # The page scrolls as a whole: the sign-ins on top, the game accounts below.
        self.body = ScrollArea(self)
        self.body.setWidgetResizable(True)
        self.body.enableTransparentBackground()
        self.body.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view = QWidget()
        self.view.setObjectName("view")
        self.view.setStyleSheet("#view{background: transparent}")
        self.body.setWidget(self.view)
        self.passportSection = PassportSection(self.passports, self.view)
        self.passportSection.signInClicked.connect(lambda: self.signInPassport())
        self.passportSection.refreshClicked.connect(self.passports.refresh)
        self.passportSection.signOutClicked.connect(self.signOutPassport)
        self.passportSection.signInAgainClicked.connect(lambda server: self.signInPassport(server))
        self.passportSection.addClicked.connect(self.addRole)
        self.panel = AccountPanel(self.view)
        self.panel.toggled.connect(self.setEnabledState)
        self.panel.addClicked.connect(self.addAccount)
        self.panel.list.setStatusSource(self._rowStatus)
        self.panel.list.accountSelected.connect(self.showAccount)
        self.panel.list.orderChanged.connect(lambda order: self._run(tr("调整顺序"), self.model.reorder, order))
        self.detail = AccountDetail(self.view)
        self.panel.setDetail(self.detail)
        self._connectDetail()
        sections = QVBoxLayout(self.view)
        sections.setContentsMargins(0, 0, 12, 24)
        sections.setSpacing(28)
        sections.addWidget(self.passportSection)
        sections.addWidget(self.panel)
        sections.addStretch(1)
        self.stack = QStackedWidget(self)
        self.stack.addWidget(self.body)
        self.stack.addWidget(self.empty)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 14, 12, 0)
        layout.setSpacing(14)
        layout.addLayout(head)
        self.notice = NoticeStrip(self, kind="warning")
        self.notice.actionClicked.connect(lambda: self.model.open_folder(None))
        self.notice.hide()
        noticeRow = QHBoxLayout()
        noticeRow.setContentsMargins(0, 0, 12, 0)
        noticeRow.addWidget(self.notice)
        layout.addLayout(noticeRow)
        self.passports.changed.connect(self._passportsChanged)
        self.passports.failed.connect(self._passportFailed)
        layout.addWidget(self.stack, 1)
        self.model.changed.connect(self._modelChanged)
        self.model.operationFinished.connect(self._operationFinished)
        qconfig.themeChanged.connect(self._restyle)
        qconfig.themeColorChanged.connect(self._restyle)
        self._setTexts()
        self._restyle()
        refresh_on_restore(self, parent, self.refresh)

    # ---------- 界面 ----------

    def _connectDetail(self):
        header, login, plan, more = self.detail.header, self.detail.login, self.detail.plan, self.detail.more
        header.renameClicked.connect(self.rename)
        header.switchClicked.connect(self.switchAccount)
        header.runClicked.connect(self.runAccount)
        header.rotateToggled.connect(lambda on: self._run(tr("参与轮流"), self.model.set_rotate, self._selected, on))
        header.folderClicked.connect(lambda: self.model.open_folder(self._selected))
        header.deleteClicked.connect(self.deleteAccount)
        header.miyousheClicked.connect(self._openLinkMenu)
        for rows in (login.loginRows, more.loginRows):
            rows.saveClicked.connect(self.saveLogin)
            rows.credentialsClicked.connect(self.editCredentials)
            rows.clearCredentialsClicked.connect(
                lambda: self._run(tr("账号密码"), self.model.clear_credentials, self._selected))
            rows.autoLoginToggled.connect(
                lambda on: self._run(tr("自动填写"), self.model.set_auto_login, self._selected, on))
        more.pathClicked.connect(self.choosePath)
        more.pathCleared.connect(lambda: self._run(tr("游戏客户端"), self.model.set_game_path, self._selected, ""))
        more.regionChanged.connect(
            lambda region: self._run(tr("国际服服务器"), self.model.set_region, self._selected, region))
        plan.planChanged.connect(lambda mode: self._run(tr("任务方案"), self.model.set_plan, self._selected, mode))
        plan.restoreClicked.connect(lambda diff: self._run(tr("恢复为共享设置"), self.model.restore_shared, self._selected, diff))
        plan.editClicked.connect(self.editPlan)
        plan.strip.dayClicked.connect(lambda run_id: self.window_.navigate(f"run:{run_id}"))

    def _setTexts(self):
        self.titleLabel.setText(tr("账号"))
        self.addButton.setText(tr("添加"))
        self.runAllButton.setText(tr("轮流运行全部"))
        self.moreButton.setToolTip(tr("更多"))
        for action, text in zip(self.addActions, (tr("登录米游社（国服）"), tr("登录 HoYoLAB（国际服）"),
                                                  tr("从游戏当前登录导入"), tr("从其他游戏客户端导入…"))):
            action.setText(text)

    def _openMoreMenu(self):
        menu = RoundMenu(parent=self)
        menu.addAction(Action(FluentIcon.FOLDER, tr("打开账号文件夹"), triggered=lambda: self.model.open_folder(None)))
        menu.addSeparator()
        clear = Action(FluentIcon.DELETE, tr("清除游戏登录信息…"), triggered=lambda: self.clearGameLogin())
        clear.setEnabled(not self.model.readonly())
        menu.addAction(clear)
        popup_menu(self, menu, self.moreButton.mapToGlobal(self.moreButton.rect().bottomLeft()))

    def retranslateUi(self):
        self._setTexts()
        self.empty.retranslateUi()
        self.panel.retranslateUi()
        self.passportSection.render()
        self.refresh()

    def _restyle(self, *_):
        style_primary(self.runAllButton)
        if self.isVisible():
            self.refresh()
        self.update()

    def _modelChanged(self):
        if self.isVisible() and not self.window().isMinimized():
            self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.model.refresh()
        self.refresh()

    def switching(self):
        """Is there anything to switch between? Rotation is on, or there are two or more accounts. Only
        then do saved game logins matter enough to show (PLAN.md, M5 step 1)."""
        return self.model.active() or len(self.model.accounts()) >= 2

    def _rowStatus(self, info):
        """The list's pill: problems, a run in progress, and the account signed in to the game. "Not run
        today" and the like aren't worth a pill on every row."""
        if self.model.active() and info.status.kind in ("running", "failed", "partial", "expired", "no_login",
                                                        "need_path"):
            return info.status.kind, info.status.text
        if self.switching() and info.login == "expired":
            return "expired", tr("登录已过期")
        if self.switching() and info.login == "missing":
            return "no_login", tr("未保存登录信息")
        if info.logged_in:
            return "login", tr("游戏当前登录")
        return "idle", ""

    def refresh(self):
        infos = self.model.accounts()
        active, reason = self.model.active(), self.model.unsupported_reason()
        problems = self.model.problems()
        self.notice.setKind("warning")
        self.notice.setText("\n".join(problems))
        self.notice.setAction(tr("打开账号文件夹"))
        self.notice.setVisible(bool(problems))
        self.panel.setState(enabled=self.model.enabled(), reason=reason)
        self.empty.setReason(reason)
        found = self.passports.unclaimed([info.uid for info in infos])
        self.empty.setPassports(self.passports, found)
        self.passportSection.setFound(found)
        readonly = self.model.readonly()
        self.addButton.setDisabled(readonly)
        self.empty.addButton.setDisabled(readonly)
        for group in (self.detail.header, self.detail.login, self.detail.plan):
            group.setDisabled(readonly)
        if readonly or self.model.busy():
            self.panel.switch.setEnabled(False)
        for button in self.empty.found.rows + self.passportSection.foundRows():
            button.addButton.setDisabled(readonly)
        self.runAllButton.setVisible(active)
        self.runAllButton.setEnabled(not self.model.busy() and any(info.rotate for info in infos))
        # The welcome page only while there's nothing at all: no game account and no sign-in.
        self.stack.setCurrentWidget(self.body if infos or self.passports.passports() else self.empty)
        if not infos:
            self._selected = None
            self.panel.list.setAccounts([], None)
            self.panel.fitList()
            self.panel.setState(enabled=self.model.enabled(), reason=reason)
            return
        uids = [info.uid for info in infos]
        if self._selected not in uids:
            self._selected = self.model.current() if self.model.current() in uids else uids[0]
        self.panel.list.setAccounts(infos, self._selected)
        self.panel.fitList()
        self.panel.setState(enabled=self.model.enabled(), reason=reason)
        self.showAccount(self._selected)

    def selected(self):
        return self._selected

    def showAccount(self, uid):
        info = next((item for item in self.model.accounts() if item.uid == uid), None)
        if info is None:
            return False
        self._selected = uid
        self.panel.list.select(uid)
        active = self.model.active()
        self.detail.setAccount(info, active=active, current=uid == self.model.current(), busy=self.model.busy(),
                               diffs=self.model.diffs(uid) if active else (),
                               detected_region=self.model.region_detected(uid) if info.server == "global" else None,
                               signed_in=bool(self.passports.passports()), switching=self.switching())
        return True

    def info(self):
        return next((item for item in self.model.accounts() if item.uid == self._selected), None)

    # ---------- 操作 ----------

    def _run(self, title, function, *args, success=""):
        try:
            outcome = function(*args)
        except Exception as exc:
            log.error(f"账号操作失败：{getattr(function, '__name__', title)} {type(exc).__name__}: {exc}")
            InfoBar.error(title, tr("操作失败，详情请查看日志"), duration=5000, parent=self.window_)
            QTimer.singleShot(0, self, self.refresh)
            return False
        if outcome is not None and not outcome.ok:
            if outcome.text:
                InfoBar.error(title, outcome.text, duration=6000, parent=self.window_)
            QTimer.singleShot(0, self, self.refresh)
            return False
        if self.model.working():
            # 在后台读写登录，完成后由 operationFinished 给出结果。
            InfoBar.info(title, outcome.text, duration=2000, parent=self.window_)
            return True
        text = (outcome.text if outcome is not None else "") or success
        if text:
            InfoBar.success(title, text, duration=3000, parent=self.window_)
        return True

    def _operationFinished(self, result):
        if result.text:
            show = InfoBar.success if result.ok else InfoBar.error
            show(tr("账号"), result.text, duration=4000, parent=self.window_)

    def setEnabledState(self, on):
        if on and not self.model.accounts():
            self.refresh()
            InfoBar.warning(tr("尚未添加账号"), tr("请先添加至少一个账号，再开启多账号轮流"), duration=4000, parent=self.window_)
            return
        if on and not EnableDialog(self.model.inherit_name(), self.window_).exec():
            self.refresh()
            return
        self._run(tr("多账号轮流运行"), self.model.set_enabled, on)

    def addAccount(self):
        dialog = AddAccountDialog(lambda: self.model.login(), self.window_)
        if dialog.exec() and dialog.login is not None and \
                self._run(tr("添加账号"), self.model.add_current, dialog.name(), "", dialog.login.uid, success=tr("登录信息已保存")):
            self.showAccount(dialog.login.uid)

    def addFromClient(self):
        path, _ = QFileDialog.getOpenFileName(self.window_, tr("选择游戏客户端"), "", "NexusAnima.exe (NexusAnima.exe)")
        if not path:
            return
        dialog = AddAccountDialog(lambda: self.model.login(path), self.window_)
        if dialog.exec() and dialog.login is not None and \
                self._run(tr("添加账号"), self.model.add_current, dialog.name(), path, dialog.login.uid, success=tr("登录信息已保存")):
            self.showAccount(dialog.login.uid)

    def clearGameLogin(self):
        if ClearLoginDialog(self.window_).exec():
            self._run(tr("清除游戏登录信息"), self.model.clear_game_login, success=tr("游戏登录信息和设置已清除"))

    def rename(self):
        info = self.info()
        if info is None:
            return
        dialog = RenameDialog(info.name, self.window_)
        if dialog.exec() and dialog.name():
            self._run(tr("修改备注名"), self.model.rename, info.uid, dialog.name())

    def switchAccount(self):
        info = self.info()
        if info is not None:
            self._run(tr("切换账号"), self.model.switch_to, info.uid)

    def runAccount(self):
        info = self.info()
        if info is not None:
            self._run(tr("只运行此账号"), self.model.run, info.uid)

    def runAll(self):
        self._run(tr("轮流运行全部"), self.model.run_all)

    def saveLogin(self):
        info = self.info()
        if info is not None:
            self._run(tr("游戏登录信息"), self.model.save_login, info.uid, success=tr("登录信息已保存"))

    def editCredentials(self):
        info = self.info()
        if info is None:
            return
        dialog = CredentialsDialog(info.name, self.window_)
        if dialog.exec():
            account, password = dialog.values()
            self._run(tr("账号密码"), self.model.save_credentials, info.uid, account, password, success=tr("已加密保存"))

    def choosePath(self):
        info = self.info()
        if info is None:
            return
        path, _ = QFileDialog.getOpenFileName(self.window_, tr("选择游戏客户端"), info.game_path, "NexusAnima.exe (NexusAnima.exe)")
        if path:
            self._run(tr("游戏客户端"), self.model.set_game_path, info.uid, path)

    def deleteAccount(self):
        info = self.info()
        if info is not None and DeleteDialog(info.name, self.window_).exec():
            self._run(tr("删除账号"), self.model.delete, info.uid, success=tr("账号已删除"))

    # ---------- 米游社 ----------

    def signInPassport(self, server="cn", method="qr"):
        from .accounts.passport_dialog import PassportSignInDialog
        dialog = PassportSignInDialog(self.passports, self.window_, server=server, method=method)
        dialog.signedIn.connect(lambda _passport: InfoBar.success(
            tr("米游社"), tr("登录成功，正在加载头像、昵称和角色"), duration=3000, parent=self.window_))
        dialog.exec()

    def signOutPassport(self, pid):
        from .accounts.dialogs import SignOutPassportDialog
        passport = next((p for p in self.passports.passports() if p.id == pid), None)
        if passport is not None and SignOutPassportDialog(passport.nickname, self.window_,
                                                          self.passports.avatar(passport)).exec():
            self.passports.sign_out(pid)

    def _passportsChanged(self):
        self.panel.list.viewport().update()
        if self.isVisible():
            self.refresh()

    def addRole(self, uid, server, name=""):
        """Save a character Miyoushe found as an account; its game login is saved later, in the game."""
        if self._run(tr("添加账号"), self.model.add_role, uid, server, name):
            self.refresh()
            self.showAccount(uid)
            if self.switching():
                # Only now does its game login matter: to switch the client to it.
                InfoBar.success(tr("已添加账号"), tr("如需切换到此账号，请先在游戏中登录，再在「切换账号」中保存登录信息"),
                                duration=6000, parent=self.window_)
            else:
                InfoBar.success(tr("已添加账号"), tr("可在「任务」页为其设置任务"), duration=4000, parent=self.window_)

    def _openLinkMenu(self, position):
        """The profile card's Miyoushe chip: pick which sign-in this account shows, or none."""
        info = self.info()
        if info is None:
            return
        passports = self.passports.passports()
        if not passports:
            self.signInPassport()
            return
        menu = RoundMenu(parent=self)
        for passport in passports:
            name = passport.nickname or tr("米游社用户")
            action = Action(FluentIcon.PEOPLE, tr("关联到「{name}」").format(name=name),
                            triggered=lambda _=False, pid=passport.id: self._link(info.uid, pid))
            action.setCheckable(True)
            action.setChecked(info.passport == passport.id)
            menu.addAction(action)
        menu.addSeparator()
        automatic = Action(FluentIcon.SYNC, tr("按 UID 自动关联"), triggered=lambda: self._link(info.uid, ""))
        automatic.setCheckable(True)
        automatic.setChecked(info.passport == "")
        menu.addAction(automatic)
        off = Action(FluentIcon.CLOSE, tr("不关联"), triggered=lambda: self._link(info.uid, "none"))
        off.setCheckable(True)
        off.setChecked(info.passport == "none")
        menu.addAction(off)
        menu.addSeparator()
        menu.addAction(Action(FluentIcon.PEOPLE, tr("登录其他米游社 / HoYoLAB 账号"), triggered=lambda: self.signInPassport()))
        popup_menu(self, menu, position)

    def _link(self, uid, link):
        self._run(tr("米游社关联"), self.model.set_passport, uid, link)

    def _passportFailed(self, message):
        if message == "expired":
            InfoBar.warning(tr("米游社 / HoYoLAB"), tr("有米游社 / HoYoLAB 账号登录已失效，请在账号页点击「重新登录」"), duration=6000,
                            parent=self.window_)
        else:
            InfoBar.error(tr("米游社"), tr("刷新米游社资料失败：{error}").format(error=message), duration=5000,
                          parent=self.window_)

    def editPlan(self):
        info = self.info()
        if info is not None and self._run(tr("切换账号"), self.model.set_current, info.uid):
            self.window_.switchTo(self.window_.taskInterface)
