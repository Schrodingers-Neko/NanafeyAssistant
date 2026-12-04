"""Whether the game is running, whoever started it, and the actions around that (PLAN.md, M3).

`GameMonitor` belongs to the main window. It looks at the process list every few seconds, so Home and
the tray know about a game that was opened before Nanafey or by the official launcher. It also tracks a
launch from the window (with cancel), ends the game on request, and applies HNAUnlocker to a game that
runs without it: automatically once per game process (setting `hnaunlocker_auto_attach`), or from
Home's button. `hnaunlocker_enable` is HNAUnlocker's master switch: turning it off (in Settings or with
Home's stop button) asks a running HNAUnlocker to restore the game and exit. Slow work (attaching,
ending, cancelling, stopping) runs on the thread pool.
"""
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from qfluentwidgets import InfoBar, InfoBarPosition

from app.common import background
from module.config import cfg
from module.hna import attach as hna_attach
from module.hna import process as game_process
from module.hna import unlocker
from module.localization import tr
from module.logger import log

POLL_MS = 3000
ENABLE_KEY = "hnaunlocker_enable"


def _logged(work):
    """work(), or the error it raised (logged): the caller always gets an answer."""
    try:
        return work()
    except Exception as error:
        log.warning(f"游戏进程操作出错：{error}")
        return error


class GameMonitor(QObject):
    changed = Signal()

    def __init__(self, window, interval=POLL_MS, scan=None):
        super().__init__(window)
        self.window = window
        self._scan_fn = scan or (lambda: game_process.scan())
        self.scan = game_process.Scan(known=False)
        self.launching = False
        self.launch_started = 0.0
        self.controller = None        # The controller of the launch in progress (for cancel)
        self.attaching = False
        self.ending = False
        self.stopping = False         # Asking HNAUnlocker to restore the game and exit
        self.attempted = set()        # Game PIDs automatic attaching already tried
        self.companions = []          # Programs started with the game (module.hna.companions.Started)
        self.timer = QTimer(self)
        self.timer.setInterval(interval)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        QTimer.singleShot(0, self.poll)
        from .settings_state import config_events
        config_events().changed.connect(self._config_changed)

    # State -----------------------------------------------------------------------------------------

    @property
    def running(self):
        return self.scan.game_pid is not None

    @property
    def unlocker_running(self):
        return self.scan.unlocker

    def unlocker_enabled(self):
        """HNAUnlocker's master switch (Settings → 启用 HNAUnlocker)."""
        return bool(cfg.get_value(ENABLE_KEY, True))

    def unlocker_missing(self):
        """The game runs without HNAUnlocker although HNAUnlocker is turned on."""
        return self.running and not self.scan.unlocker and not self.launching and self.unlocker_enabled()

    def unlocker_unconfirmed(self):
        """HNAUnlocker is on and installed, but its risks aren't confirmed: Home asks before using it."""
        try:
            return unlocker.unconfirmed(cfg)
        except Exception as error:
            log.warning(f"查找 HNAUnlocker 失败：{error}")
            return False

    def can_stop_unlocker(self):
        """Home offers the stop button: the game runs with HNAUnlocker and nothing else is in progress."""
        return (self.running and self.scan.unlocker and not self.launching and not self.attaching
                and not self.ending and not self.stopping)

    @Slot(object)
    def _config_changed(self, keys):
        if ENABLE_KEY not in keys:
            return
        if not self.unlocker_enabled():
            self.stop_unlocker()  # Off means off: restore a game HNAUnlocker is attached to.
        self.changed.emit()

    @Slot()
    def poll(self):
        scan = self._scan_fn()
        if not scan.known:
            return
        changed = scan != self.scan
        previous, self.scan = self.scan, scan
        if previous.known and previous.game_pid is None and scan.game_pid is not None:
            self._startCompanions()
        elif previous.known and previous.game_pid is not None and scan.game_pid is None:
            self._stopCompanions()
        if self.launching:
            if scan.game_pid is not None:
                self.launching, self.controller = False, None
                changed = True
            elif time.monotonic() - self.launch_started > self._launch_limit():
                self.launching, self.controller = False, None
                changed = True
                log.warning("游戏没有在启动超时时间内出现")
                InfoBar.warning(tr("游戏没有出现"), tr("在启动超时时间内没有发现游戏进程，可以再试一次"),
                                duration=6000, position=InfoBarPosition.TOP, parent=self.window)
        if not self.launching and not self.attaching and not _unlocker_busy() and hna_attach.should_auto_attach(
                cfg, scan, attempted=self.attempted):
            self.attach(automatic=True)
        if changed:
            self.changed.emit()

    def _startCompanions(self):
        """The game just started (seen live, not already running when Nanafey opened): start the user's
        programs that go with it."""
        from module.hna import companions
        listed = companions.load(cfg)
        if not any(item.enabled for item in listed):
            return

        def done(result):
            self.companions = result if isinstance(result, list) else []
        self._run(lambda: companions.start(listed), done)

    def _stopCompanions(self):
        started, self.companions = self.companions, []
        if any(item.companion.close_with_game and item.pid for item in started):
            from module.hna import companions
            self._run(lambda: companions.stop(started), lambda _result: None)

    def _launch_limit(self):
        try:
            return max(1, int(cfg.get_value("start_game_timeout", 10))) * 60
        except (TypeError, ValueError):
            return 600

    def _run(self, work, done):
        background.run(lambda: _logged(work), lambda result, _error: done(result))

    # Launch ----------------------------------------------------------------------------------------

    def begin_launch(self, controller):
        self.launching, self.launch_started, self.controller = True, time.monotonic(), controller
        self.changed.emit()

    def launch_failed(self):
        if self.launching:
            self.launching, self.controller = False, None
            self.changed.emit()

    def cancel_launch(self):
        """Stop a launch in progress: the HNAUnlocker session it started, and the game if it appeared."""
        if not self.launching:
            return
        controller = self.controller
        self.launching, self.controller, self.ending = False, None, True
        self.changed.emit()

        def work():
            session = getattr(controller, "unlocker_session", None)
            process = getattr(session, "process", None)
            if process is not None:
                try:
                    if process.poll() is None:
                        process.terminate()
                except Exception:
                    pass
            return game_process.close_game(wait=3)

        def done(result):
            self.ending = False
            log.info(f"已取消启动游戏（{result}）")
            self.poll()
            self.changed.emit()
        self._run(work, done)

    # End game --------------------------------------------------------------------------------------

    def end_game(self):
        if self.ending or not self.running:
            return
        self.ending = True
        self.changed.emit()

        def done(result):
            self.ending = False
            if result == "failed" or isinstance(result, Exception):
                InfoBar.error(tr("没能结束游戏"), tr("请手动关闭游戏"), duration=6000,
                              position=InfoBarPosition.TOP, parent=self.window)
            else:
                log.info(f"已结束游戏（{result}）")
            self.poll()
            self.changed.emit()
        self._run(game_process.close_game, done)

    # Stop HNAUnlocker -------------------------------------------------------------------------------

    def stop_unlocker(self):
        """Turn HNAUnlocker off and ask the running one to restore the game and exit (`--stop`).

        The game keeps running. Home's stop button and switching 启用 HNAUnlocker off both end here. The
        game process is left alone afterwards: turning HNAUnlocker back on offers to apply it, but doesn't
        attach automatically.
        """
        if not self.can_stop_unlocker():
            return
        self.attempted.add(self.scan.game_pid)
        self.stopping = True  # Before the switch changes: its change event comes straight back here.
        if self.unlocker_enabled():
            cfg.set_value(ENABLE_KEY, False)
        self.changed.emit()

        def work():
            from module.hna import unlocker
            if not hna_attach.ENABLED:  # Tests: never reach a real HNAUnlocker or game.
                return "disabled", None
            path = unlocker.resolve_path(cfg)
            if path is None:
                return "not_installed", None
            return unlocker.stop_session(path)

        def done(result):
            self.stopping = False
            watcher = getattr(self.window, "unlockerWatcher", None)
            if watcher is not None:
                watcher.skip_current()  # The user asked for this stop; it isn't an unexpected one.
            self._report_stop(result)
            self.poll()
            self.changed.emit()
        self._run(work, done)

    def _report_stop(self, result):
        status, code = result if isinstance(result, tuple) else ("failed", None)
        if status == "stopped":
            log.info("已停止 HNAUnlocker 并还原游戏，游戏继续运行")
            InfoBar.success(tr("已停止 HNAUnlocker"), tr("帧率上限、视场角和反虚化已还原，游戏继续运行"),
                            duration=4000, position=InfoBarPosition.TOP, parent=self.window)
        elif status in ("not_running", "disabled"):
            log.info(f"停止 HNAUnlocker：没有可停止的会话（{status}）")
        elif status == "restore_failed":
            log.warning("HNAUnlocker 已停止，但没能完全还原游戏（退出码 5）")
            InfoBar.warning(tr("HNAUnlocker 已停止，但没能完全还原游戏"),
                            tr("游戏中可能还留有部分修改，重新启动游戏即可恢复原状"),
                            orient=Qt.Orientation.Vertical, isClosable=True, duration=-1,
                            position=InfoBarPosition.TOP, parent=self.window)
        else:
            if status == "unsupported":
                reason = tr("当前 HNAUnlocker 版本不支持停止，请在「设置 → 游戏与启动」中更新")
            elif status == "not_installed":
                reason = tr("找不到 HNAUnlocker 程序")
            elif status == "timeout":
                reason = tr("HNAUnlocker 没有回应")
            elif status == "unreachable":
                reason = tr("无法联系 HNAUnlocker")
            elif code is not None:
                from module.hna import unlocker
                reason = tr("{reason}（退出码 {code}）").format(reason=tr(unlocker.exit_reason(code)), code=code)
            else:
                reason = tr("未知")
            log.warning(f"停止 HNAUnlocker 失败：{status} {code}")
            InfoBar.warning(tr("没能停止 HNAUnlocker"), tr("原因：{reason}").format(reason=reason),
                            orient=Qt.Orientation.Vertical, isClosable=True, duration=8000,
                            position=InfoBarPosition.TOP, parent=self.window)

    # Attach ----------------------------------------------------------------------------------------

    def attach(self, automatic=False):
        if self.attaching or not self.running or _unlocker_busy():
            return
        pid = self.scan.game_pid
        self.attempted.add(pid)
        self.attaching = True
        self.changed.emit()
        if automatic:
            log.info("游戏已打开但没有 HNAUnlocker，正在自动附加")

        def work():
            return hna_attach.attach(cfg, pid)

        def done(result):
            self.attaching = False
            watcher = getattr(self.window, "unlockerWatcher", None)
            if watcher is not None:
                watcher.skip_current()  # This result is reported here; don't report it twice.
            self._report_attach(result, automatic)
            self.poll()
            self.changed.emit()
        self._run(work, done)

    def _report_attach(self, result, automatic):
        if isinstance(result, Exception):
            result = hna_attach.AttachResult("failed", str(result))
        outcome = result.outcome
        if outcome == "applied":
            log.info(f"HNAUnlocker 已附加到游戏：{result.text}")
            InfoBar.success(tr("HNAUnlocker 已应用到游戏"), result.text, duration=4000,
                            position=InfoBarPosition.TOP, parent=self.window)
        elif outcome == "pending":
            log.info("HNAUnlocker 已附加，正在等待游戏加载")
        elif outcome == "unsupported":
            if not automatic:
                InfoBar.info(tr("需要更新 HNAUnlocker"),
                             tr("附加到已打开的游戏需要 HNAUnlocker 0.5.0 或以上，可在「设置 → 游戏与启动」中更新"),
                             duration=6000, position=InfoBarPosition.TOP, parent=self.window)
        elif outcome == "not_installed":
            if not automatic:
                InfoBar.info(tr("未安装 HNAUnlocker"), tr("可在「设置 → 游戏与启动」中安装"), duration=5000,
                             position=InfoBarPosition.TOP, parent=self.window)
        elif outcome == "failed":
            log.warning(f"HNAUnlocker 未能附加到游戏：{result.text}")
            InfoBar.warning(tr("HNAUnlocker 未能应用到游戏"),
                            tr("原因：{reason}").format(reason=result.text or tr("未知")) + "\n"
                            + tr("可以稍后在主页再试，或重新通过助手启动游戏"),
                            orient=Qt.Orientation.Vertical, isClosable=True, duration=-1,
                            position=InfoBarPosition.TOP, parent=self.window)


def _unlocker_busy():
    """HNAUnlocker is being installed or uninstalled: don't start it meanwhile."""
    from app.content.hna_setup import installing
    return installing()


def monitor_for(window):
    monitor = getattr(window, "gameMonitor", None)
    from shiboken6 import isValid
    if not isinstance(monitor, GameMonitor) or not isValid(monitor):  # Qt may have deleted it.
        monitor = GameMonitor(window)
        try:
            window.gameMonitor = monitor
        except AttributeError:
            pass
    return monitor
