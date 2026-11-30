"""Settings card that installs or updates HNAUnlocker from its official release."""
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, Slot
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets import InfoBar, InfoBarPosition, MessageBox, PushSettingCard

from module.config import cfg
from module.hna import setup
from module.localization import tr
from module.logger import log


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
        self.refresh()

    def refresh(self):
        if self.task is not None:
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
        if self.task is not None or not self.confirm():
            return
        self.task = _Install()
        self.task.signals.progress.connect(self.progress)
        self.task.signals.done.connect(self.finished)
        self.card.button.setEnabled(False)
        self.card.setContent(tr("正在准备安装 HNAUnlocker"))
        QThreadPool.globalInstance().start(self.task)


def build_card(host):
    host.hnaSetup = HnaSetupCard(host)
    return host.hnaSetup.card
