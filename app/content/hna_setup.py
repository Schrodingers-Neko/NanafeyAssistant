"""Settings card that installs or updates HNAUnlocker from its official release."""
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, Slot
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets import InfoBar, InfoBarPosition, MessageBox, PushSettingCard

from module.config import cfg
from module.hna import setup
from module.localization import tr
from module.logger import log


_installing = [False]  # One HNAUnlocker install at a time, whether the card or the auto-updater runs it.


def installing():
    return _installing[0]


class _Signals(QObject):
    progress = Signal(object, object)
    done = Signal(object, str)


class _Install(QRunnable):
    def __init__(self):
        super().__init__()
        self.signals = _Signals()

    def run(self):
        def write_log(level, message):
            getattr(log, level, log.info)(message)

        try:
            result = setup.install(cfg, log=write_log, progress=self.signals.progress.emit)
        except setup.InstallError as error:
            log.error(f"安装 HNAUnlocker 失败：{error}")
            self.signals.done.emit(None, str(error))
        except Exception as error:  # The worker must always report back, or the button stays disabled.
            log.exception("安装 HNAUnlocker 时发生意外错误")
            self.signals.done.emit(None, tr("安装 HNAUnlocker 时发生意外错误：{error}").format(error=error))
        else:
            self.signals.done.emit(result, "")


def _version_text(version):
    return ".".join(map(str, version)) if version else tr("未知版本")


def describe(status):
    """(card text, button text) for the current install."""
    if status.path is None:
        return tr("未安装。安装后才能应用帧率、视场角和防淡出"), tr("安装")
    text = tr("已安装 {version}：{path}").format(version=_version_text(status.version), path=status.path)
    if not status.usable:
        return text + " · " + tr("版本过旧，需要更新到 {version} 或以上").format(
            version=".".join(map(str, setup.unlocker.MIN_VERSION))), tr("更新")
    if status.update_available:
        return text + " · " + tr("可更新到 {version}").format(version=setup.RELEASE.label), tr("更新")
    return text, tr("重新安装")


class HnaSetupCard(QObject):
    """Owns the card and the background install. Its slots run on the GUI thread."""

    def __init__(self, host):
        super().__init__(host.card_parent)
        self.host = host
        self.task = None
        self.card = PushSettingCard(tr("安装"), FIF.DOWNLOAD, tr("HNAUnlocker 程序"), "", parent=host.card_parent)
        self.card.clicked.connect(self.start)
        self.card.refresh_status = self.refresh
        # Shows an automatic update as it runs. Kept here: without a window the updater is only ours.
        self.updater = updater_for(host.window)
        self.updater.changed.connect(self.refresh)
        self.refresh()

    def refresh(self):
        if self.task is not None:
            return
        if installing():
            self.card.setContent(tr("正在自动更新 HNAUnlocker，请稍候"))
            self.card.button.setEnabled(False)
            return
        try:
            text, button = describe(setup.status(cfg))
        except Exception as error:
            log.warning(f"读取 HNAUnlocker 状态失败：{error}")
            text, button = tr("无法读取 HNAUnlocker 状态"), tr("安装")
        self.card.setContent(text)
        self.card.button.setText(button)
        self.card.button.setEnabled(True)

    @Slot(object, object)
    def progress(self, done, total):
        if done is None:
            return
        if total and done >= total:
            self.card.setContent(tr("正在安装 HNAUnlocker，首次安装可能还需要下载 Microsoft 运行时，请稍候"))
        elif total:
            self.card.setContent(tr("正在下载 HNAUnlocker 安装程序：{done:.1f} / {total:.1f} MB").format(
                done=done / 1048576, total=total / 1048576))
        else:
            self.card.setContent(tr("正在下载 HNAUnlocker 安装程序：{done:.1f} MB").format(done=done / 1048576))

    @Slot(object, str)
    def finished(self, result, error):
        self.task = None
        _installing[0] = False
        self.refresh()
        home = getattr(self.host.window, "launcherInterface", None)
        if home is not None:
            home.refreshLaunchPanel()  # Home's "update available" note goes away (or stays, on failure).
        if error:
            InfoBar.error(tr("HNAUnlocker 安装失败"), error, orient=Qt.Orientation.Vertical, isClosable=True,
                          position=InfoBarPosition.TOP, duration=-1, parent=self.host.window)
        else:
            InfoBar.success(tr("HNAUnlocker 已安装"), result.path, isClosable=True,
                            position=InfoBarPosition.TOP, duration=5000, parent=self.host.window)

    def confirm(self):
        box = MessageBox(
            tr("安装 HNAUnlocker"),
            tr("将从 GitHub 下载 HNAUnlocker {version} 的官方安装程序（约 {size} MB），校验无误后安装到这台电脑。"
               "如果缺少 Microsoft .NET 8 或 Windows App 运行时，安装程序会一并下载安装。\n\n"
               "HNAUnlocker 会修改游戏进程，可能违反游戏的用户协议。安装期间请保持网络连接，不要关闭助手。").format(
                version=setup.RELEASE.label, size=round(setup.RELEASE.size / 1048576)),
            self.host.window,
        )
        box.yesButton.setText(tr("安装"))
        box.cancelButton.setText(tr("取消"))
        return bool(box.exec())

    @Slot()
    def start(self):
        if self.task is not None or installing() or not self.confirm():
            return
        _installing[0] = True
        self.task = _Install()
        self.task.signals.progress.connect(self.progress)
        self.task.signals.done.connect(self.finished)
        self.card.button.setEnabled(False)
        self.card.setContent(tr("正在准备安装 HNAUnlocker"))
        QThreadPool.globalInstance().start(self.task)


def build_card(host):
    host.hnaSetup = HnaSetupCard(host)
    return host.hnaSetup.card


class UnlockerAutoUpdater(QObject):
    """Brings an installed HNAUnlocker up to the release this Nanafey pins, without asking.

    Runs a few seconds after start, and again whenever the game monitor reports a change, so an update
    that had to wait for HNAUnlocker to exit goes ahead once it has. At most one attempt per session:
    a failure is reported once and the user can still update from Settings.
    """
    changed = Signal()

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.task = None
        self.done = False       # Tried (or nothing to do) this session

    @property
    def busy(self):
        return self.task is not None

    @Slot()
    def maybe_update(self):
        from module.hna import content
        if self.done or self.task is not None or installing() or not content.NETWORK_ENABLED:
            return
        monitor = getattr(self.window, "gameMonitor", None)
        if monitor is not None and monitor.launching:
            return  # Not while a launch through HNAUnlocker is starting; the next change retries.
        try:
            reason = setup.auto_update_block(cfg)
        except Exception as error:
            log.warning(f"检查 HNAUnlocker 是否需要更新失败：{error}")
            self.done = True
            return
        if reason == "running":
            return  # The installer can't replace a running HNAUnlocker: wait for it to exit.
        self.done = True
        if reason:
            return
        log.info(f"正在自动将 HNAUnlocker 更新到 {setup.RELEASE.label}")
        _installing[0] = True
        self.task = _Install()
        self.task.signals.done.connect(self.finished)
        QThreadPool.globalInstance().start(self.task)
        self.changed.emit()
        self._refresh_views()

    @Slot(object, str)
    def finished(self, result, error):
        self.task = None
        _installing[0] = False
        if error:
            InfoBar.warning(tr("HNAUnlocker 自动更新失败"),
                            error + "\n" + tr("可在「设置 → 游戏与启动 → HNAUnlocker 程序」中手动更新"),
                            orient=Qt.Orientation.Vertical, isClosable=True, duration=-1,
                            position=InfoBarPosition.TOP, parent=self.window)
        else:
            version = ".".join(map(str, result.version)) if result.version else setup.RELEASE.label
            log.info(f"HNAUnlocker 已自动更新到 {version}")
            InfoBar.success(tr("HNAUnlocker 已自动更新到 {version}").format(version=version), "", duration=4000,
                            position=InfoBarPosition.TOP, parent=self.window)
        self.changed.emit()
        self._refresh_views()

    def _refresh_views(self):
        home = getattr(self.window, "launcherInterface", None)
        if home is not None:
            home.refreshLaunchPanel()


def updater_for(window):
    updater = getattr(window, "unlockerUpdater", None)
    from shiboken6 import isValid
    if not isinstance(updater, UnlockerAutoUpdater) or not isValid(updater):  # Qt may have deleted it.
        updater = UnlockerAutoUpdater(window)
        try:
            window.unlockerUpdater = updater
        except AttributeError:
            pass
    return updater
