"""Whether the game is running, whoever started it, and the actions around that (PLAN.md, M3).

`GameMonitor` belongs to the main window. It looks at the process list every few seconds, so Home and
the tray know about a game that was opened before Nanafey or by the official launcher. It also tracks a
launch from the window (with cancel), ends the game on request, and applies HNAUnlocker to a game that
runs without it: automatically once per game process (setting `hnaunlocker_auto_attach`), or from
Home's button. Slow work (attaching, ending, cancelling) runs on the thread pool.
"""
import time

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, QTimer, Signal, Slot
from qfluentwidgets import InfoBar, InfoBarPosition

from module.config import cfg
from module.hna import attach as hna_attach
from module.hna import process as game_process
from module.localization import tr
from module.logger import log

POLL_MS = 3000


class _Signals(QObject):
    done = Signal(object)


class _Work(QRunnable):
    def __init__(self, work):
        super().__init__()
        self.work = work
        self.signals = _Signals()

    def run(self):
        try:
            result = self.work()
        except Exception as error:  # The worker must always report back.
            log.warning(f"游戏进程操作出错：{error}")
            result = error
        try:
            self.signals.done.emit(result)
        except RuntimeError:
            pass  # The window closed meanwhile.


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
        self.attempted = set()        # Game PIDs automatic attaching already tried
        self.companions = []          # Programs started with the game (module.hna.companions.Started)
        self._jobs = set()
        self.timer = QTimer(self)
        self.timer.setInterval(interval)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        QTimer.singleShot(0, self.poll)

    # State -----------------------------------------------------------------------------------------

    @property
    def running(self):
        return self.scan.game_pid is not None

    @property
    def unlocker_running(self):
        return self.scan.unlocker

    def unlocker_missing(self):
        """The game runs without HNAUnlocker although HNAUnlocker is turned on."""
        return (self.running and not self.scan.unlocker and not self.launching
                and bool(cfg.get_value("hnaunlocker_enable", True)))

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
        if not self.launching and not self.attaching and hna_attach.should_auto_attach(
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
        job = _Work(work)
        job.signals.done.connect(done)
        self._jobs.add(job)
        job.signals.done.connect(lambda _result, job=job: self._jobs.discard(job))
        QThreadPool.globalInstance().start(job)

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

    # Attach ----------------------------------------------------------------------------------------

    def attach(self, automatic=False):
        if self.attaching or not self.running:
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
