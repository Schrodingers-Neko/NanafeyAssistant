"""Game files: check for updates, update, pre-download, verify and repair (PLAN.md, M4).

`GameFilesService` belongs to the main window and runs one background job at a time, so Home's
launch panel and the cards in Settings → Game → Game files always show the same state. The work itself
is in `module.hna.game_files`; this runs it off the GUI thread, tracks progress, and explains the outcome
in plain words.
"""
import os
import threading
import time

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, QTimer, Signal, Slot
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets import InfoBar, InfoBarPosition, MessageBox, PushSettingCard

from module.config import cfg
from module.hna import GAME_EXE, game_files
from module.hna.sophon.api import SophonError
from module.localization import tr
from module.logger import log

UPDATE_KINDS = ("check", "update", "predownload", "install")
WRITING_KINDS = ("update", "repair", "install")  # Jobs that write game files: the game mustn't start meanwhile.
PENDING_INSTALL = "game_install_folder"   # Config: where an unfinished install is, to offer "continue"
RECHECK_SECONDS = 60 * 60


def size_text(count):
    if count >= 1024 ** 3:
        return tr("{size:.2f} GB").format(size=count / 1024 ** 3)
    return tr("{size:.1f} MB").format(size=count / 1024 ** 2)


def reason_text(reason):
    """A plain-language reason for a code from the library; anything else is shown as it is."""
    texts = {
        "game_running": tr("游戏正在运行，请先关闭游戏"),
        "unlocker_running": tr("HNAUnlocker 正在运行，请先关闭它"),
        "no_space": tr("游戏所在的磁盘空间不足"),
        "no_game": tr("未找到游戏，请先在「运行方式」中设置游戏路径"),
        "files_busy": tr("另一个更新、修复或预下载正在进行（可能是计划任务），请等它完成"),
        "unsafe_path": tr("官方文件列表中有指向游戏文件夹外的路径，已停止"),
        "swap_failed": tr("替换文件时出错（文件可能正被占用），已还原到更新前的状态"),
        "rollback_failed": tr("替换文件时出错，且有文件没能还原。请运行「校验游戏文件」修复"),
        "not_in_manifest": tr("官方文件列表中没有这个文件"),
        "plugin_unavailable": tr("官方没有提供这个文件所需的补丁"),
        "not_empty": tr("所选文件夹里有其他文件，请选择空文件夹"),
        "invalid": tr("安装位置无效，请重新选择"),
    }
    return texts.get(reason, reason)


class _Signals(QObject):
    progress = Signal(object)
    done = Signal(object, object)


class _Job(QRunnable):
    """Runs work(progress, cancelled) on the thread pool and always reports back once."""

    def __init__(self, kind, work):
        super().__init__()
        self.kind = kind
        self.work = work
        self.stop = threading.Event()
        self.signals = _Signals()

    def run(self):
        try:
            result = self.work(self.signals.progress.emit, self.stop.is_set)
        except game_files.Busy as error:
            self.signals.done.emit(None, reason_text(error.args[0]))
        except SophonError as error:
            log.warning(f"游戏文件：无法连接官方服务器：{error}")
            self.signals.done.emit(None, tr("无法连接官方服务器，请检查网络后重试（{error}）").format(error=error))
        except Exception as error:  # The job must report back, or the buttons stay disabled.
            log.exception("游戏文件操作发生意外错误")
            self.signals.done.emit(None, tr("发生意外错误：{error}").format(error=error))
        else:
            self.signals.done.emit(result, None)


class _Speed:
    """Download speed over the last few seconds."""

    def __init__(self):
        self.samples = []

    def update(self, downloaded):
        now = time.monotonic()
        self.samples.append((now, downloaded))
        while len(self.samples) > 2 and now - self.samples[0][0] > 5:
            self.samples.pop(0)
        (start, first), (end, last) = self.samples[0], self.samples[-1]
        return (last - first) / (end - start) if end - start >= 1 else None


class GameFilesService(QObject):
    """One job at a time for the selected client's files. Slots run on the GUI thread.

    `changed` fires whenever the state, the progress text or a note changes; views re-read everything.
    """
    changed = Signal()

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.job = None
        self.status = self.main = self.pre = self.remote = None
        self.problems = []
        self.paused = False
        self.notes = {"update": "", "verify": ""}
        self.progress_text = ""
        self.fraction = None          # 0..1 while a job reports sizes
        self.stoppable = True
        self.checked_at = 0.0
        self.speed = _Speed()

    # State -----------------------------------------------------------------------------------------

    @property
    def kind(self):
        return self.job.kind if self.job is not None else ""

    @property
    def writing(self):
        return self.kind in WRITING_KINDS

    def folder(self):
        return game_files.game_folder(cfg)

    def sync(self):
        """Forget what was found for another folder (the game path changed)."""
        if self.job is None and self.status is not None and self.status.folder != self.folder():
            self.status = self.main = self.pre = self.remote = None
            self.problems, self.paused = [], False
            self.notes = {"update": "", "verify": ""}
            self.changed.emit()

    def update_available(self):
        return self.status is not None and self.status.update_available

    def pending_install(self):
        """The folder of an install that was started and not finished (paused, or the app closed), or ""."""
        folder = cfg.get_value(PENDING_INSTALL) or ""
        return folder if isinstance(folder, str) and game_files.install_state(folder) == "resume" else ""

    def can_install(self):
        """No game is set up, so Home and Settings offer to install one."""
        return self.folder() is None

    def predownload_available(self):
        return self.status is not None and not self.status.update_available and self.status.predownload_available

    # Messages --------------------------------------------------------------------------------------

    def info(self, kind, title, text=""):
        bar = {"success": InfoBar.success, "warning": InfoBar.warning, "error": InfoBar.error}[kind]
        bar(title, text, orient=Qt.Orientation.Vertical, isClosable=True, position=InfoBarPosition.TOP,
            duration=5000 if kind == "success" else -1, parent=self.window)

    def confirm(self, title, text, yes):
        box = MessageBox(title, text, self.window)
        box.yesButton.setText(yes)
        box.cancelButton.setText(tr("取消"))
        return bool(box.exec())

    # Running jobs ----------------------------------------------------------------------------------

    def _start(self, kind, work, text, stoppable=True):
        if self.job is not None:
            return False
        self.job = _Job(kind, work)
        self.job.signals.progress.connect(self._progress)
        self.job.signals.done.connect(self._finished)
        self.speed = _Speed()
        self.progress_text, self.fraction, self.stoppable = text, None, stoppable
        self.notes["update" if kind in UPDATE_KINDS else "verify"] = ""
        QThreadPool.globalInstance().start(self.job)
        self.changed.emit()
        return True

    def stop(self):
        if self.job is not None and self.stoppable:
            self.job.stop.set()
            self.stoppable = False
            self.changed.emit()

    @Slot(object)
    def _progress(self, value):
        if self.job is None:
            return
        kind = self.job.kind
        if kind in ("update", "predownload"):
            stage, done, total, downloaded = value
            if stage == "check":
                text = tr("正在检查本地文件：{done} / {total}").format(done=size_text(done), total=size_text(total))
            elif stage == "apply":
                self.stoppable = False
                text = tr("正在替换文件，请不要关闭助手")
            else:
                text = tr("正在下载：{done} / {total}").format(done=size_text(done), total=size_text(total))
                speed = self.speed.update(downloaded)
                if speed:
                    text += " · " + tr("{speed}/s").format(speed=size_text(speed))
                    if done < total and kind == "predownload":
                        text += " · " + tr("还需约 {minutes} 分钟").format(
                            minutes=max(1, round((total - done) / speed / 60)))
        elif kind == "install":
            done, total = value
            text = tr("正在下载游戏：{done} / {total}").format(done=size_text(done), total=size_text(total))
            speed = self.speed.update(done)
            if speed:
                text += " · " + tr("{speed}/s").format(speed=size_text(speed))
                if done < total:
                    text += " · " + tr("还需约 {minutes} 分钟").format(minutes=max(1, round((total - done) / speed / 60)))
        else:
            done, total = value
            template = tr("正在校验：{done} / {total}") if kind == "verify" else tr("正在修复：已下载 {done} / {total}")
            text = template.format(done=size_text(done), total=size_text(total))
        self.progress_text = text
        self.fraction = min(1.0, done / total) if total else None
        self.changed.emit()

    @Slot(object, object)
    def _finished(self, result, error):
        kind, self.job = self.job.kind, None
        self.progress_text, self.fraction, self.stoppable = "", None, True
        if error:
            self.changed.emit()
            if not (kind == "check" and self._quiet):
                title = {"check": tr("检查更新失败"), "update": tr("更新未完成"), "predownload": tr("预下载未完成"),
                         "verify": tr("校验未完成"), "repair": tr("修复未完成"), "install": tr("安装未完成")}[kind]
                self.info("error", title, error)
            return
        getattr(self, f"_{kind}_done")(result)
        self.changed.emit()

    _quiet = False

    def _check_done(self, result):
        self.status, self.main, self.pre = result
        self.remote = None
        self.checked_at = time.monotonic()

    def _update_done(self, result):
        self.paused = result.cancelled
        if result.ok:
            self.info("success", tr("游戏已更新到 {version}").format(version=result.version))
            self.status, self.remote, self.problems = None, None, []
            QTimer.singleShot(0, self.check)
            return
        if result.cancelled:
            return
        if result.error:
            self.info("error", tr("更新未完成"), reason_text(result.error) + (
                "" if result.error == "rollback_failed" else "\n" + tr("游戏仍是原来的版本，可以正常启动")))
        else:
            path, reason = next(iter(result.failed.items()))
            self.info("error", tr("更新未完成"), tr("{path}：{reason}").format(path=path, reason=reason_text(reason))
                      + "\n" + tr("游戏仍是原来的版本，可以正常启动；已下载的部分会保留"))

    def _install_done(self, outcome):
        folder, result = outcome
        self.paused = result.cancelled
        if result.ok:
            cfg.set_value("game_path", os.path.join(folder, GAME_EXE))
            cfg.set_value(PENDING_INSTALL, "")
            self.paused = False
            self.info("success", tr("游戏已安装"), tr("《崩坏：因缘精灵》{version} 已安装到 {folder}").format(
                version=result.version, folder=folder))
            self.status, self.remote, self.problems = None, None, []
            QTimer.singleShot(0, self.check)
            return
        if result.cancelled:
            return
        if result.error == "no_space":
            self.info("error", tr("安装未完成"), tr("所选磁盘空间不足。已下载的文件会保留，腾出空间后可以继续安装"))
        elif result.error:
            self.info("error", tr("安装未完成"), reason_text(result.error))
        elif result.failed:
            path, reason = next(iter(result.failed.items()))
            self.info("error", tr("有 {count} 个文件没能下载").format(count=len(result.failed)),
                      tr("{path}：{reason}").format(path=path, reason=reason_text(reason)) + "\n" +
                      tr("已下载的文件会保留，稍后点「继续安装」重试"))

    def _predownload_done(self, result):
        if result.ok:
            self.notes["update"] = tr("{version} 已预下载完成，正式更新时只需替换文件").format(
                version=self.status.predownload)
        elif result.error:
            self.info("error", tr("预下载未完成"), reason_text(result.error))
        elif result.failed:
            self.info("error", tr("预下载未完成"), tr("有 {count} 个数据块下载失败，请稍后重试").format(
                count=len(result.failed)))

    def _verify_done(self, outcome):
        (self.status, self.main, self.pre), self.remote, result = outcome
        self.checked_at = time.monotonic()
        if result is None:  # The game needs an update first.
            self.info("warning", tr("请先更新游戏"),
                      tr("游戏版本不是最新的 {version}，更新后再校验").format(version=self.status.latest))
            return
        self.problems = list(result.problems)
        if result.cancelled:
            return
        if result.ok:
            self.notes["verify"] = tr("全部 {count} 个文件正常").format(count=result.total)
        else:
            names = "\n".join(p.path for p in self.problems[:5]) + ("\n…" if len(self.problems) > 5 else "")
            self.info("warning", tr("发现 {count} 个文件缺失或损坏").format(count=len(self.problems)), names)

    def _repair_done(self, result):
        failed = set(result.failed)
        self.problems = [p for p in self.problems if p.path in failed]
        if result.ok:
            self.notes["verify"] = tr("已修复 {count} 个文件").format(count=len(result.repaired))
            self.info("success", tr("已修复 {count} 个文件").format(count=len(result.repaired)))
        elif result.failed:
            path, reason = next(iter(result.failed.items()))
            self.info("error", tr("有 {count} 个文件没能修复").format(count=len(result.failed)),
                      tr("{path}：{reason}").format(path=path, reason=reason_text(reason)))

    # Actions ---------------------------------------------------------------------------------------

    def check(self, quiet=False):
        """Ask the server for the latest version. quiet: failures only go to the log (automatic checks)."""
        if self.folder() is None:
            return False
        self._quiet = quiet

        def work(_progress, _cancelled):
            return game_files.check(cfg)
        return self._start("check", work, tr("正在检查更新"), stoppable=False)

    def maybe_check(self):
        """Check in the background unless it was done recently (Home calls this when it's shown)."""
        from module.hna import content
        recent = self.checked_at and time.monotonic() - self.checked_at < RECHECK_SECONDS
        if content.NETWORK_ENABLED and self.job is None and not recent:
            self.check(quiet=True)

    def _latest(self):
        """The latest build with its manifest; fetched once per check and reused (worker thread)."""
        remote = self.remote
        if remote is None:
            remote = game_files.fetch_remote(self.status.server, self.main)
        return remote

    def update(self):
        status = self.status
        if self.job is not None or status is None or not status.update_available:
            return
        if not self.paused and not self.confirm(
                tr("更新游戏"),
                tr("将从官方服务器下载 {version} 的新文件，全部下载并校验后再替换，期间可以暂停。\n\n"
                   "更新时请不要启动游戏或 HNAUnlocker。下载完成前取消或出错，游戏仍保持原来的版本。").format(
                    version=status.latest),
                tr("更新")):
            return
        latest = self._latest

        def work(progress, cancelled):
            return game_files.run_update(status.folder, latest(), progress=progress, cancelled=cancelled,
                                         settings=game_files.download_settings(cfg))
        self._start("update", work, tr("正在准备更新"))

    def startInstall(self):
        """Home's and Settings' install button: continue a paused install, or choose where to install."""
        if self.job is not None or not self.can_install():
            return
        pending = self.pending_install()
        if pending and self.paused:
            self.install(pending)
            return
        from .install_dialog import InstallDialog
        dialog = InstallDialog(self.window, pending)
        if not dialog.exec():
            return
        folder = dialog.folder()
        if dialog.state == "installed":
            cfg.set_value("game_path", os.path.join(folder, GAME_EXE))
            self.info("success", tr("已设为游戏路径"), os.path.join(folder, GAME_EXE))
            self.changed.emit()
            QTimer.singleShot(0, self.check)
            return
        self.install(folder)

    def install(self, folder):
        if self.job is not None:
            return
        cfg.set_value(PENDING_INSTALL, folder)

        def work(progress, cancelled):
            remote = game_files.latest_remote(cfg)
            result = game_files.run_install(folder, remote, settings=game_files.download_settings(cfg),
                                            progress=lambda done, total: progress((done, total)),
                                            cancelled=cancelled)
            return folder, result
        self._start("install", work, tr("正在获取官方文件列表"))

    def predownload(self):
        status, pre = self.status, self.pre
        if self.job is not None or status is None or pre is None:
            return
        latest = self._latest

        def work(progress, cancelled):
            return game_files.run_predownload(status.folder, status.server, pre, latest(), progress=progress,
                                              cancelled=cancelled, settings=game_files.download_settings(cfg))
        self._start("predownload", work, tr("正在准备预下载"))

    def verify(self):
        if self.job is not None:
            return

        def work(progress, cancelled):
            status, main, pre = game_files.check(cfg)
            if status is None:
                raise game_files.Busy("no_game")
            if status.update_available:
                return (status, main, pre), None, None
            remote = game_files.fetch_remote(status.server, main)
            return (status, main, pre), remote, game_files.run_verify(
                status.folder, remote, cancelled=cancelled, progress=lambda done, total: progress((done, total)))
        self._start("verify", work, tr("正在获取官方文件列表"))

    def repair(self):
        if self.job is not None or not self.problems or self.status is None or self.remote is None:
            return
        folder, remote, problems = self.status.folder, self.remote, list(self.problems)
        if not self.confirm(tr("修复游戏文件"),
                            tr("将从官方服务器重新下载 {count} 个缺失或损坏的文件（最多 {size}），校验无误后替换。\n\n"
                               "修复时请不要启动游戏或 HNAUnlocker。").format(
                                count=len(problems), size=size_text(sum(p.expected.size for p in problems))),
                            tr("修复")):
            return

        def work(progress, cancelled):
            return game_files.run_repair(folder, problems, remote, cancelled=cancelled,
                                         settings=game_files.download_settings(cfg),
                                         progress=lambda done, total: progress((done, total)))
        self._start("repair", work, tr("正在准备修复"))

    # Texts shared by the views ---------------------------------------------------------------------

    def version_text(self):
        status = self.status
        if self.notes["update"]:
            return self.notes["update"]
        if status is None:
            return tr("检查官方服务器上是否有新版本")
        if status.update_available:
            if status.installed == status.latest:
                text = tr("{version} 有补丁更新").format(version=status.installed)
            else:
                text = tr("可从 {installed} 更新到 {latest}").format(
                    installed=status.installed or tr("未知版本"), latest=status.latest)
            if self.paused:
                text += " · " + tr("已暂停，已下载的部分会保留")
            return text
        text = tr("已是最新版本 {version}").format(version=status.installed)
        if status.predownload_available:
            text += " · " + tr("可预下载 {version}").format(version=status.predownload)
        return text


def service_for(window):
    """The window's service, created on first use (Settings can be built before or without one)."""
    service = getattr(window, "gameFiles", None)
    from shiboken6 import isValid
    if not isinstance(service, GameFilesService) or not isValid(service):  # Qt may have deleted it.
        service = GameFilesService(window)
        try:
            window.gameFiles = service
        except AttributeError:
            pass
    return service


class GameFilesCards(QObject):
    """The two cards in Settings → Game → Game files: a view of the service."""

    def __init__(self, host, service):
        super().__init__(host.card_parent)
        self.service = service
        self.updateCard = PushSettingCard(tr("检查更新"), FIF.UPDATE, tr("游戏版本"), "", parent=host.card_parent)
        self.verifyCard = PushSettingCard(tr("校验"), FIF.SEARCH, tr("校验游戏文件"), "", parent=host.card_parent)
        self.updateCard.clicked.connect(self.updateClicked)
        self.verifyCard.clicked.connect(self.verifyClicked)
        service.changed.connect(self.render)
        self.render()

    def refresh(self):
        self.service.sync()
        self.render()

    @Slot()
    def render(self):
        service, kind = self.service, self.service.kind
        has_game = service.folder() is not None
        update, verify = self.updateCard, self.verifyCard
        if kind in UPDATE_KINDS:
            update.setContent(service.progress_text)
            update.button.setText(tr("暂停") if kind != "check" else tr("检查更新"))
            update.button.setEnabled(service.stoppable and kind != "check")
        elif not has_game:
            pending = service.pending_install()
            update.setContent(tr("有一次没完成的安装：{folder}").format(folder=pending) if pending else
                              tr("未找到游戏。可以从官方服务器下载安装，或在「运行方式」中设置游戏路径"))
            update.button.setText(tr("继续安装") if pending else tr("安装游戏"))
            update.button.setEnabled(True)
        else:
            update.setContent(service.version_text())
            if service.update_available():
                update.button.setText(tr("继续更新") if service.paused else tr("更新"))
            elif service.predownload_available():
                update.button.setText(tr("预下载"))
            else:
                update.button.setText(tr("检查更新"))
            update.button.setEnabled(not kind)

        if kind in ("verify", "repair"):
            verify.setContent(service.progress_text)
            verify.button.setText(tr("取消"))
            verify.button.setEnabled(service.stoppable)
            return
        if service.problems:
            verify.setContent(tr("发现 {count} 个文件缺失或损坏，修复最多需要下载 {size}").format(
                count=len(service.problems), size=size_text(sum(p.expected.size for p in service.problems))))
            verify.button.setText(tr("修复"))
        else:
            verify.setContent(service.notes["verify"] or tr("检查游戏文件是否缺失或损坏，并从官方服务器修复"))
            verify.button.setText(tr("校验"))
        verify.button.setEnabled(has_game and not kind)

    @Slot()
    def updateClicked(self):
        service = self.service
        if service.kind in UPDATE_KINDS:
            service.stop()
        elif service.can_install():
            service.startInstall()
        elif service.update_available():
            service.update()
        elif service.predownload_available():
            service.predownload()
        else:
            service.check()

    @Slot()
    def verifyClicked(self):
        service = self.service
        if service.kind in ("verify", "repair"):
            service.stop()
        elif service.problems:
            service.repair()
        else:
            service.verify()


def build_cards(host):
    host.gameFiles = GameFilesCards(host, service_for(host.window))
    return host.gameFiles.updateCard, host.gameFiles.verifyCard
