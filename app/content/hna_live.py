"""Send HNAUnlocker setting changes (FPS, field of view, anti-fade) to the game that's running.

Changes are sent a moment after the last edit, so dragging a slider sends one update. With no
HNAUnlocker running nothing is sent: the values take effect at the next launch. If the game is running
without HNAUnlocker (say it stopped with an error part-way through), the user is told so, with
HNAUnlocker's own reason when there is one, instead of the change silently going nowhere.

`UnlockerWatcher` also notices the moment a background HNAUnlocker session ends with an error while the
game keeps running, so the user learns that FPS / FOV / anti-fade stopped applying without having to
change a setting first.
"""
import os

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, QTimer, Signal, Slot
from qfluentwidgets import InfoBar, InfoBarPosition

from module.config import cfg
from module.hna import unlocker
from module.localization import tr
from module.logger import log

from .settings_state import config_events

DELAY_MS = 700


WATCH_MS = 10_000


class _Signals(QObject):
    done = Signal(str, object, object)


def _stopped_reason():
    """HNAUnlocker's reason when its last background session ended with an error, else None."""
    trouble = unlocker.trouble(unlocker.read_status(unlocker.status_file_path()))
    return trouble[1] if trouble else None


class _Apply(QRunnable):
    def __init__(self, path, options):
        super().__init__()
        self.path, self.options = path, options
        self.signals = _Signals()

    def run(self):
        from module.hna.setup import is_running
        detail = None
        try:
            status, code = unlocker.apply_live(self.path, self.options, running=is_running)
            if status == "not_running" and unlocker.game_running():
                status, detail = "game_alone", _stopped_reason()
        except Exception as error:  # apply_live doesn't raise; the worker must still report back.
            log.warning(f"应用 HNAUnlocker 设置失败：{error}")
            status, code = "unreachable", None
        try:
            self.signals.done.emit(status, code, detail)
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

    @Slot(str, object, object)
    def finished(self, status, code, detail=None):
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
        elif status == "game_alone":
            log.warning(f"游戏正在运行但 HNAUnlocker 没有运行，新设置无法应用：{detail or '未知原因'}")
            text = tr("HNAUnlocker 已停止：{reason}").format(reason=detail) if detail else \
                tr("游戏不是通过 HNAUnlocker 启动的，或 HNAUnlocker 已经退出")
            InfoBar.warning(tr("HNAUnlocker 没有在运行，新设置无法应用到游戏"),
                            text + "\n" + tr("设置已保存，下次通过助手启动游戏时生效"),
                            orient=Qt.Orientation.Vertical, duration=8000,
                            position=InfoBarPosition.TOP, parent=self.window)
        elif status == "degraded":
            log.warning("HNAUnlocker 已失去对游戏的访问，正在尝试还原，新设置未应用")
            InfoBar.warning(tr("新设置未能应用到正在运行的游戏"),
                            tr("HNAUnlocker 已失去对游戏的访问，正在尝试还原") + "\n"
                            + tr("设置已保存，下次通过助手启动游戏时生效"),
                            orient=Qt.Orientation.Vertical, duration=8000,
                            position=InfoBarPosition.TOP, parent=self.window)
        elif status == "unsupported":
            InfoBar.info(tr("新设置将在下次启动游戏时生效"), tr("当前 HNAUnlocker 版本不支持运行中修改"),
                         duration=4000, position=InfoBarPosition.TOP, parent=self.window)
        # "not_running" / "unknown": nothing to tell; the values apply at the next launch.


class UnlockerWatcher(QObject):
    """Tells the user when a background HNAUnlocker session ends with an error while the game keeps running.

    Every few seconds it only looks at the status file's timestamp; the file is read when it changes,
    and the process list is checked only for a session that ended badly. Each session is reported once,
    and a status file left over from before the window opened is never reported.
    """

    def __init__(self, window, path=None, interval=WATCH_MS):
        super().__init__(window)
        self.window = window
        self.path = path or unlocker.status_file_path()
        self.seen = self._stamp()
        self.reported = set()
        self.timer = QTimer(self)
        self.timer.setInterval(interval)
        self.timer.timeout.connect(self.poll)
        self.timer.start()

    def _stamp(self):
        try:
            return os.stat(self.path).st_mtime_ns
        except OSError:
            return None

    @Slot()
    def poll(self):
        stamp = self._stamp()
        if stamp is None or stamp == self.seen:
            return
        status = unlocker.read_status(self.path)
        if status is None:
            return  # Half-written: look again next time.
        self.seen = stamp
        trouble = unlocker.trouble(status)
        if trouble is None:
            return
        kind, reason = trouble
        key = (status.get("pid"), status.get("gamePid"), kind)
        if key in self.reported or not unlocker.game_running():
            return  # One message per session and kind; nothing to say once the game is gone too.
        self.reported.add(key)
        if kind == "degraded":
            log.warning(f"HNAUnlocker 已失去对游戏的访问，正在尝试还原：{reason}")
            title = tr("HNAUnlocker 已失去对游戏的访问")
            note = tr("它正在尝试还原所做的修改；在此期间不接受新设置")
        else:
            log.warning(f"HNAUnlocker 已停止，游戏仍在运行：{reason}（退出码 {status.get('exitCode')}）")
            title = tr("HNAUnlocker 已停止，游戏仍在运行")
            note = tr("帧率上限、视场角和防淡出在重新通过助手启动游戏之前不再生效")
        InfoBar.warning(title, tr("原因：{reason}").format(reason=reason) + "\n" + note,
                        orient=Qt.Orientation.Vertical, isClosable=True, duration=-1,
                        position=InfoBarPosition.TOP, parent=self.window)

    def skip_current(self):
        """Don't report what the status file says now (the caller already told the user)."""
        self.seen = self._stamp()
