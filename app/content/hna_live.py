"""Send HNAUnlocker setting changes (FPS, field of view, anti-fade) to the game that's running.

Changes are sent a moment after the last edit, so dragging a slider sends one update. With no
HNAUnlocker running nothing is sent: the values take effect at the next launch.
"""
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, QTimer, Signal, Slot
from qfluentwidgets import InfoBar, InfoBarPosition

from module.config import cfg
from module.hna import unlocker
from module.localization import tr
from module.logger import log

from .settings_state import config_events

DELAY_MS = 700


class _Signals(QObject):
    done = Signal(str, object)


class _Apply(QRunnable):
    def __init__(self, path, options):
        super().__init__()
        self.path, self.options = path, options
        self.signals = _Signals()

    def run(self):
        from module.hna.setup import is_running
        try:
            status, code = unlocker.apply_live(self.path, self.options, running=is_running)
        except Exception as error:  # apply_live doesn't raise; the worker must still report back.
            log.warning(f"应用 HNAUnlocker 设置失败：{error}")
            status, code = "unreachable", None
        try:
            self.signals.done.emit(status, code)
        except RuntimeError:
            pass  # The window closed meanwhile.


class UnlockerLiveApplier(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.task = None
        self.pending = False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(DELAY_MS)
        self.timer.timeout.connect(self.apply)
        config_events().changed.connect(self.changed)

    @Slot(object)
    def changed(self, keys):
        if keys & unlocker.LIVE_KEYS and cfg.get_value("hnaunlocker_enable", True):
            self.timer.start()  # Restarted by every edit: only the last value is sent.

    def apply(self):
        if self.task is not None:
            self.pending = True  # Send again with the newest values once this answer is in.
            return
        path = unlocker.resolve_path(cfg)
        if path is None:
            return
        self.task = _Apply(path, unlocker.UnlockerOptions.from_config(cfg))
        self.task.signals.done.connect(self.finished)
        QThreadPool.globalInstance().start(self.task)

    @Slot(str, object)
    def finished(self, status, code):
        self.task = None
        if self.pending:
            self.pending = False
            self.apply()
            return
        if status == "applied":
            from app.home_interface import unlocker_summary
            log.info("已将 HNAUnlocker 设置应用到正在运行的游戏")
            InfoBar.success(tr("已应用到正在运行的游戏"), unlocker_summary(), duration=2500,
                            position=InfoBarPosition.TOP, parent=self.window)
        elif status in ("timeout", "failed", "unreachable"):
            if status == "failed":
                detail = tr("{reason}（退出码 {code}）").format(reason=tr(unlocker.exit_reason(code)), code=code)
            elif status == "timeout":
                detail = tr("正在运行的 HNAUnlocker 没有回应")
            else:
                detail = tr("无法联系 HNAUnlocker")
            log.warning(f"HNAUnlocker 设置未能应用到正在运行的游戏：{status} {code}")
            InfoBar.warning(tr("新设置未能应用到正在运行的游戏"),
                            detail + "\n" + tr("设置已保存，下次启动游戏时生效"),
                            orient=Qt.Orientation.Vertical, duration=6000,
                            position=InfoBarPosition.TOP, parent=self.window)
        elif status == "unsupported":
            InfoBar.info(tr("新设置将在下次启动游戏时生效"), tr("当前 HNAUnlocker 版本不支持运行中修改"),
                         duration=4000, position=InfoBarPosition.TOP, parent=self.window)
        # "not_running" / "unknown": nothing to tell; the values apply at the next launch.
