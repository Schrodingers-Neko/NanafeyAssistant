"""Settings → Game → Game files: check for updates, update, pre-download, verify and repair (PLAN.md, M4).

Two cards share one background job at a time. The work itself is in `module.hna.game_files`; this
only runs it off the GUI thread, shows progress, and explains the outcome in plain words.
"""
import threading
import time

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, Slot
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets import InfoBar, InfoBarPosition, MessageBox, PushSettingCard

from module.config import cfg
from module.hna import game_files
from module.hna.sophon.api import SophonError
from module.localization import tr
from module.logger import log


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
        "unsafe_path": tr("官方文件列表中有指向游戏文件夹外的路径，已停止"),
        "swap_failed": tr("替换文件时出错（文件可能正被占用），已还原到更新前的状态"),
        "rollback_failed": tr("替换文件时出错，且有文件没能还原。请运行「校验游戏文件」修复"),
        "not_in_manifest": tr("官方文件列表中没有这个文件"),
        "plugin_unavailable": tr("官方没有提供这个文件所需的补丁"),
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
    """Download speed over the last few seconds, and the time left at that speed."""

    def __init__(self):
        self.samples = []

    def update(self, downloaded):
        now = time.monotonic()
        self.samples.append((now, downloaded))
        while len(self.samples) > 2 and now - self.samples[0][0] > 5:
            self.samples.pop(0)
        (start, first), (end, last) = self.samples[0], self.samples[-1]
        return (last - first) / (end - start) if end - start >= 1 else None


class GameFilesController(QObject):
    """Owns the update card and the verify card. Its slots run on the GUI thread."""

    def __init__(self, host):
        super().__init__(host.card_parent)
        self.host = host
        self.job = None
        self.status = self.remote = self.pre = None
        self.problems = []
        self.paused = False
        self.speed = _Speed()
        self.updateCard = PushSettingCard(tr("检查更新"), FIF.UPDATE, tr("游戏版本"), "", parent=host.card_parent)
        self.verifyCard = PushSettingCard(tr("校验"), FIF.SEARCH, tr("校验游戏文件"), "", parent=host.card_parent)
        self.updateCard.clicked.connect(self.updateClicked)
        self.verifyCard.clicked.connect(self.verifyClicked)
        self.updateCard.refresh_status = self.refresh
        self.refresh()

    # Showing state ---------------------------------------------------------------------------------

    def refresh(self):
        """Describe the cards from what is known; called again when the game path may have changed."""
        if self.job is not None:
            return
        folder = game_files.game_folder(cfg)
        if self.status is not None and self.status.folder != folder:
            self.status = self.remote = self.pre = None
            self.problems = []
        self.updateCard.button.setEnabled(True)
        self.verifyCard.button.setEnabled(folder is not None)
        if folder is None:
            self.updateCard.setContent(tr("未找到游戏，请先在「运行方式」中设置游戏路径"))
            self.updateCard.button.setText(tr("检查更新"))
            self.updateCard.button.setEnabled(False)
            self.verifyCard.setContent(tr("检查游戏文件是否缺失或损坏，并从官方服务器修复"))
            self.verifyCard.button.setText(tr("校验"))
            return
        self.updateCard.setContent(self.update_text())
        self.updateCard.button.setText(self.update_button())
        if self.problems:
            self.verifyCard.setContent(tr("发现 {count} 个文件缺失或损坏，修复最多需要下载 {size}").format(
                count=len(self.problems), size=size_text(sum(p.expected.size for p in self.problems))))
            self.verifyCard.button.setText(tr("修复"))
        else:
            self.verifyCard.setContent(tr("检查游戏文件是否缺失或损坏，并从官方服务器修复"))
            self.verifyCard.button.setText(tr("校验"))

    def update_text(self):
        status = self.status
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

    def update_button(self):
        status = self.status
        if status is not None and status.update_available:
            return tr("继续更新") if self.paused else tr("更新")
        if status is not None and status.predownload_available:
            return tr("预下载")
        return tr("检查更新")

    def info(self, kind, title, text=""):
        bar = {"success": InfoBar.success, "warning": InfoBar.warning, "error": InfoBar.error}[kind]
        bar(title, text, orient=Qt.Orientation.Vertical, isClosable=True, position=InfoBarPosition.TOP,
            duration=5000 if kind == "success" else -1, parent=self.host.window)

    def confirm(self, title, text, yes):
        box = MessageBox(title, text, self.host.window)
        box.yesButton.setText(yes)
        box.cancelButton.setText(tr("取消"))
        return bool(box.exec())

    # Running jobs ----------------------------------------------------------------------------------

    def start(self, kind, work, card, text, stop_text=None):
        self.job = _Job(kind, work)
        self.job.signals.progress.connect(self.progress)
        self.job.signals.done.connect(self.finished)
        self.speed = _Speed()
        other = self.verifyCard if card is self.updateCard else self.updateCard
        other.button.setEnabled(False)
        card.setContent(text)
        card.button.setText(stop_text or tr("取消"))
        card.button.setEnabled(stop_text is not False)
        QThreadPool.globalInstance().start(self.job)

    def stop(self):
        if self.job is not None:
            self.job.stop.set()
            (self.updateCard if self.job.kind in ("check", "update", "predownload") else self.verifyCard) \
                .button.setEnabled(False)

    @Slot(object)
    def progress(self, value):
        if self.job is None:
            return
        kind = self.job.kind
        if kind in ("update", "predownload"):
            stage, done, total, downloaded = value
            if stage == "check":
                text = tr("正在检查本地文件：{done} / {total}").format(done=size_text(done), total=size_text(total))
            elif stage == "apply":
                self.updateCard.button.setEnabled(False)
                text = tr("正在替换文件，请不要关闭助手")
            else:
                text = tr("正在下载：{done} / {total}").format(done=size_text(done), total=size_text(total))
                speed = self.speed.update(downloaded)
                if speed:
                    text += " · " + tr("{speed}/s").format(speed=size_text(speed))
                    if done < total and kind == "predownload":
                        left = (total - done) / speed
                        text += " · " + tr("还需约 {minutes} 分钟").format(minutes=max(1, round(left / 60)))
            self.updateCard.setContent(text)
        elif kind == "verify":
            done, total = value
            self.verifyCard.setContent(tr("正在校验：{done} / {total}").format(done=size_text(done),
                                                                          total=size_text(total)))
        elif kind == "repair":
            done, total = value
            self.verifyCard.setContent(tr("正在修复：已下载 {done} / {total}").format(done=size_text(done),
                                                                                total=size_text(total)))

    @Slot(object, object)
    def finished(self, result, error):
        kind, self.job = self.job.kind, None
        if error:
            self.refresh()
            title = {"check": tr("检查更新失败"), "update": tr("更新未完成"), "predownload": tr("预下载未完成"),
                     "verify": tr("校验未完成"), "repair": tr("修复未完成")}[kind]
            self.info("error", title, error)
            return
        getattr(self, f"_{kind}_done")(result)

    def _check_done(self, result):
        self.status, self.remote, self.pre = result
        self.refresh()

    def _update_done(self, result):
        self.paused = result.cancelled
        if result.ok:
            self.info("success", tr("游戏已更新到 {version}").format(version=result.version))
            self.status = None
            self.problems = []
            self.refresh()
            self.startCheck()
            return
        self.refresh()
        if result.cancelled:
            return
        if result.error:
            self.info("error", tr("更新未完成"), reason_text(result.error) + (
                "" if result.error == "rollback_failed" else "\n" + tr("游戏仍是原来的版本，可以正常启动")))
        else:
            path, reason = next(iter(result.failed.items()))
            self.info("error", tr("更新未完成"), tr("{path}：{reason}").format(path=path, reason=reason_text(reason))
                      + "\n" + tr("游戏仍是原来的版本，可以正常启动；已下载的部分会保留"))

    def _predownload_done(self, result):
        self.refresh()
        if result.ok:
            self.updateCard.setContent(tr("{version} 已预下载完成，正式更新时只需替换文件").format(
                version=self.status.predownload))
        elif result.error:
            self.info("error", tr("预下载未完成"), reason_text(result.error))
        elif result.failed:
            self.info("error", tr("预下载未完成"), tr("有 {count} 个数据块下载失败，请稍后重试").format(
                count=len(result.failed)))

    def _verify_done(self, outcome):
        (self.status, self.remote, self.pre), result = outcome
        if result is None:  # The game needs an update first.
            self.refresh()
            self.info("warning", tr("请先更新游戏"),
                      tr("游戏版本不是最新的 {version}，更新后再校验").format(version=self.status.latest))
            return
        self.problems = list(result.problems)
        self.refresh()
        if result.cancelled:
            return
        if result.ok:
            self.verifyCard.setContent(tr("全部 {count} 个文件正常").format(count=result.total))
        else:
            names = "\n".join(p.path for p in self.problems[:5]) + ("\n…" if len(self.problems) > 5 else "")
            self.info("warning", tr("发现 {count} 个文件缺失或损坏").format(count=len(self.problems)), names)

    def _repair_done(self, result):
        failed = set(result.failed)
        self.problems = [p for p in self.problems if p.path in failed]
        self.refresh()
        if result.ok:
            self.verifyCard.setContent(tr("已修复 {count} 个文件").format(count=len(result.repaired)))
            self.info("success", tr("已修复 {count} 个文件").format(count=len(result.repaired)))
        elif result.failed:
            path, reason = next(iter(result.failed.items()))
            self.info("error", tr("有 {count} 个文件没能修复").format(count=len(result.failed)),
                      tr("{path}：{reason}").format(path=path, reason=reason_text(reason)))

    # Buttons ---------------------------------------------------------------------------------------

    def startCheck(self):
        def work(_progress, _cancelled):
            return game_files.check(cfg)
        self.start("check", work, self.updateCard, tr("正在检查更新"), stop_text=False)

    @Slot()
    def updateClicked(self):
        if self.job is not None:
            self.stop()
            return
        status = self.status
        if status is None or not (status.update_available or status.predownload_available):
            self.startCheck()
            return
        folder, remote = status.folder, self.remote
        if status.update_available:
            if not self.paused and not self.confirm(
                    tr("更新游戏"),
                    tr("将从官方服务器下载 {version} 的新文件，全部下载并校验后再替换，期间可以暂停。\n\n"
                       "更新时请不要启动游戏或 HNAUnlocker。下载完成前取消或出错，游戏仍保持原来的版本。").format(
                        version=status.latest),
                    tr("更新")):
                return

            def work(progress, cancelled):
                return game_files.run_update(folder, remote, progress=progress, cancelled=cancelled)
            self.start("update", work, self.updateCard, tr("正在准备更新"), tr("暂停"))
            return
        server, pre = status.server, self.pre

        def work(progress, cancelled):
            return game_files.run_predownload(folder, server, pre, remote, progress=progress, cancelled=cancelled)
        self.start("predownload", work, self.updateCard, tr("正在准备预下载"), tr("暂停"))

    @Slot()
    def verifyClicked(self):
        if self.job is not None:
            self.stop()
            return
        if self.problems and self.status is not None and self.remote is not None:
            folder, remote, problems = self.status.folder, self.remote, list(self.problems)
            if not self.confirm(tr("修复游戏文件"),
                                tr("将从官方服务器重新下载 {count} 个缺失或损坏的文件（最多 {size}），校验无误后替换。\n\n"
                                   "修复时请不要启动游戏或 HNAUnlocker。").format(
                                    count=len(problems), size=size_text(sum(p.expected.size for p in problems))),
                                tr("修复")):
                return

            def work(progress, cancelled):
                return game_files.run_repair(folder, problems, remote, progress=lambda done, total: progress(
                    (done, total)), cancelled=cancelled)
            self.start("repair", work, self.verifyCard, tr("正在准备修复"))
            return

        def work(progress, cancelled):
            checked = game_files.check(cfg)
            status, remote, _pre = checked
            if status is None:
                raise game_files.Busy("no_game")
            if status.update_available:
                return checked, None
            return checked, game_files.run_verify(status.folder, remote, cancelled=cancelled,
                                                  progress=lambda done, total: progress((done, total)))
        self.start("verify", work, self.verifyCard, tr("正在获取官方文件列表"))


def build_cards(host):
    host.gameFiles = GameFilesController(host)
    return host.gameFiles.updateCard, host.gameFiles.verifyCard
