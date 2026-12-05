"""Home (主页): the Fufu-style launcher page. Official background, banners, news and Start Game.

The window paints the background (app/home/background.py); this page is transparent and only places
the glass panels. Content comes from HoYoPlay through module/hna/content.py, cached on disk and
refreshed in the background, so the page never waits on the network.
"""
import os

from PySide6.QtCore import QObject, QRunnable, QSize, QThreadPool, QTimer, Signal, Slot
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import CaptionLabel, ProgressBar, PrimaryPushButton, TransparentPushButton, TransparentToolButton
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets import setCustomStyleSheet

from module.config import cfg
from module.hna import content as hoyoplay
from module.localization import tr
from module.logger import log

from .common.icon import UiIcon
from .home.background import home_background
from .home.widgets import GlassPanel, HomeToolbar, NewsCard

MARGIN = 28


class _LoadSignals(QObject):
    done = Signal(object)


def content_source(config=cfg):
    """(server, HoYoPlay language) Home shows: the Server setting (or the client's) and the UI language."""
    from module.hna import servers
    from module.localization import get_current_language
    return servers.resolve(config), servers.content_language(get_current_language())


class _Load(QRunnable):
    def __init__(self, force, source):
        super().__init__()
        self.force = force
        self.source = source
        self.signals = _LoadSignals()

    def run(self):
        try:
            from module.update.download_proxy import get_update_download_requests_proxies
            server, language = self.source
            result = hoyoplay.refresh(server=server, language=language, force=self.force,
                                      video=bool(cfg.get_value("home_video_background", False)),
                                      proxies=get_update_download_requests_proxies())
        except Exception as error:  # refresh() doesn't raise; this guards the page against surprises.
            log.warning(f"主页内容刷新失败：{error}")
            result = hoyoplay.Refresh(None, False, str(error))
        result.source = self.source
        try:
            self.signals.done.emit(result)
        except RuntimeError:
            pass  # The window closed while the refresh ran; nobody is left to show it.


class HomeContentLoader(QObject):
    """Runs one refresh at a time and periodically while the window is open."""

    loaded = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._task = None
        self.timer = QTimer(self)
        self.timer.setInterval(hoyoplay.REFRESH_SECONDS * 1000)
        self.timer.timeout.connect(lambda: self.start())

    @property
    def running(self):
        return self._task is not None

    def start(self, force=False, source=None):
        if self._task is not None:
            return False
        self._task = _Load(force, source or content_source())
        self._task.signals.done.connect(self._finished)
        QThreadPool.globalInstance().start(self._task)
        self.timer.start()
        return True

    @Slot(object)
    def _finished(self, result):
        self._task = None
        self.loaded.emit(result)


def unlocker_setup_state(config=cfg):
    """("install" | "update" | "", version text) for HNAUnlocker itself: missing, older than the pinned
    release Nanafey installs, or fine. A missing HNAUnlocker is offered even while it's switched off (its
    settings are grey until it's installed); an update only while it's on."""
    from module.hna import setup
    try:
        status = setup.status(config)
    except Exception as error:
        log.warning(f"读取 HNAUnlocker 版本失败：{error}")
        return "", ""
    if status.path is None:
        return "install", setup.RELEASE.label
    if not config.get_value("hnaunlocker_enable", True):
        return "", ""
    if status.update_available or not status.usable:
        return "update", setup.RELEASE.label
    return "", ""


def unlocker_installing():
    """HNAUnlocker is being installed or uninstalled (Settings card or the auto-updater)."""
    from app.content.hna_setup import installing
    return installing()


def unlocker_unconfirmed(config=cfg):
    """HNAUnlocker is on and installed, but the user hasn't confirmed its risks yet (module.consent)."""
    from module.hna import unlocker
    try:
        return unlocker.unconfirmed(config)
    except Exception as error:
        log.warning(f"查找 HNAUnlocker 失败：{error}")
        return False


def unlocker_summary(config=cfg):
    """One line describing what Start Game will apply, e.g. "HNAUnlocker · 120 FPS · 反虚化"."""
    if not config.get_value("hnaunlocker_enable", True):
        return tr("HNAUnlocker 未启用")
    from module.hna import unlocker
    if unlocker.resolve_path(config) is None:
        return tr("HNAUnlocker 未安装")
    options = unlocker.UnlockerOptions.from_config(config)
    parts = ["HNAUnlocker", f"{options.fps} FPS"]
    if options.fov:
        parts.append(tr("视场角 {fov:+g}°").format(fov=options.fov))
    if options.anti_fade:
        parts.append(tr("反虚化"))
    return " · ".join(parts)


class LaunchPanel(GlassPanel):
    """Bottom-right: what HNAUnlocker will apply, and the big button, like Fufu's.

    The big button follows the game: Start Game; "Launching…" with a cancel button next to it; End Game
    while the game runs (whoever started it), with a stop button next to it while HNAUnlocker is attached
    (it turns HNAUnlocker off, which restores the game; the game keeps running). An update turns it into Update (Pause while it runs); a
    pre-download gets its own small button. Progress of any game-files job shows above the buttons.
    The HNAUnlocker label turns into "apply to the game" when the game runs without HNAUnlocker.
    """

    def __init__(self, parent=None):
        super().__init__(parent, radius=30)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 8, 8, 8)
        outer.setSpacing(6)
        self.progressRow = QWidget(self)
        progress = QVBoxLayout(self.progressRow)
        progress.setContentsMargins(4, 6, 10, 0)
        progress.setSpacing(4)
        self.progressLabel = CaptionLabel(self.progressRow)
        self.progressBar = ProgressBar(self.progressRow)
        self.progressBar.setRange(0, 1000)
        progress.addWidget(self.progressLabel)
        progress.addWidget(self.progressBar)
        self.progressRow.hide()
        outer.addWidget(self.progressRow)
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        outer.addLayout(layout)
        self.unlockerButton = TransparentPushButton(self)
        self.unlockerButton.setToolTip(tr("HNAUnlocker 设置"))
        self.predownloadButton = TransparentToolButton(FIF.DOWNLOAD, self)
        self.predownloadButton.setFixedSize(QSize(40, 40))
        self.predownloadButton.hide()
        self.cancelButton = TransparentToolButton(FIF.CLOSE, self)
        self.cancelButton.setFixedSize(QSize(40, 40))
        self.cancelButton.setToolTip(tr("取消启动"))
        self.cancelButton.hide()
        self.stopUnlockerButton = TransparentToolButton(UiIcon.STOP, self)
        self.stopUnlockerButton.setFixedSize(QSize(40, 40))
        self.stopUnlockerButton.setIconSize(QSize(16, 16))
        self.stopUnlockerButton.setToolTip(tr("停止 HNAUnlocker 并还原游戏（游戏继续运行）"))
        self.stopUnlockerButton.hide()
        self.startButton = PrimaryPushButton(FIF.PLAY, tr("开始游戏"), self)
        self.startButton.setFixedSize(QSize(180, 44))
        self.startButton.setIconSize(QSize(18, 18))
        font = self.startButton.font()
        font.setPixelSize(16)
        font.setBold(True)
        self.startButton.setFont(font)
        # Added to Fluent's own button style (a plain setStyleSheet would replace it and drop the fill).
        pill = "PrimaryPushButton { border-radius: 22px; }"
        setCustomStyleSheet(self.startButton, pill, pill)
        layout.addWidget(self.unlockerButton)
        layout.addWidget(self.predownloadButton)
        layout.addWidget(self.cancelButton)
        layout.addWidget(self.stopUnlockerButton)
        layout.addWidget(self.startButton)
        self.launchEnabled = True
        self.files = None
        self.monitor = None
        self.mode = "start"          # What the big button does: start, launching, ending, end, update, install, pause
        self.chipMode = "options"    # The HNAUnlocker label: options (its settings), setup (install / update), attach, attaching (busy)
        self.refresh()

    def showFiles(self, service, monitor=None):
        """Show the game and game-files state on the big button, the extra buttons and the progress line."""
        self.files = service
        if monitor is not None:
            self.monitor = monitor
        monitor = self.monitor
        kind = service.kind
        running = kind in ("update", "predownload", "verify", "repair", "install")
        self.progressRow.setVisible(running)
        if running:
            self.progressLabel.setText(service.progress_text)
            self.progressBar.setValue(round((service.fraction or 0) * 1000))
        launching = monitor is not None and monitor.launching
        if kind in ("update", "install"):
            self._big("pause", tr("暂停"), FIF.PAUSE, service.stoppable)
        elif launching:
            self._big("launching", tr("正在启动…"), FIF.PLAY, False)
        elif monitor is not None and monitor.ending:
            self._big("ending", tr("正在结束…"), FIF.POWER_BUTTON, False)
        elif monitor is not None and monitor.running:
            self._big("end", tr("结束游戏"), FIF.POWER_BUTTON, not service.writing)
        elif service.update_available():
            self._big("update", tr("继续更新") if service.paused else tr("更新游戏"), FIF.DOWNLOAD, not kind)
        elif service.can_install():
            self._big("install", tr("继续安装") if service.pending_install() else tr("安装游戏"), FIF.DOWNLOAD,
                      not kind)
        else:
            updating = getattr(self, "updater", None) is not None and self.updater.busy
            self._big("start", tr("开始游戏"), FIF.PLAY, self.launchEnabled and not service.writing and not updating)
        self.cancelButton.setVisible(launching)
        stopping = monitor is not None and monitor.stopping
        self.stopUnlockerButton.setVisible(monitor is not None and (stopping or monitor.can_stop_unlocker()))
        self.stopUnlockerButton.setEnabled(not stopping)
        predownloading = kind == "predownload"
        self.predownloadButton.setVisible(predownloading or service.predownload_available())
        self.predownloadButton.setIcon(FIF.PAUSE if predownloading else FIF.DOWNLOAD)
        self.predownloadButton.setEnabled(service.stoppable if predownloading else not kind)
        if service.status is not None and service.status.predownload:
            self.predownloadButton.setToolTip(tr("暂停预下载") if predownloading else
                                              tr("预下载 {version}").format(version=service.status.predownload))
        self.refresh()

    def _big(self, mode, text, icon, enabled):
        self.mode = mode
        self.startButton.setText(text)
        self.startButton.setIcon(icon)
        self.startButton.setEnabled(enabled)

    def refresh(self):
        monitor = self.monitor
        updater = getattr(self, "updater", None)
        if updater is not None and updater.busy:
            self.chipMode, text = "attaching", tr("正在更新 HNAUnlocker…")
            self.unlockerButton.setToolTip(tr("正在把 HNAUnlocker 更新到 Nanafey 附带的版本"))
        elif monitor is not None and monitor.attaching:
            self.chipMode, text = "attaching", tr("正在应用 HNAUnlocker…")
            self.unlockerButton.setToolTip(tr("HNAUnlocker 正在附加到游戏"))
        elif monitor is not None and monitor.stopping:
            self.chipMode, text = "attaching", tr("正在停止 HNAUnlocker…")
            self.unlockerButton.setToolTip(tr("HNAUnlocker 正在还原游戏"))
        elif unlocker_installing():
            self.chipMode, text = "attaching", tr("正在安装或卸载 HNAUnlocker…")
            self.unlockerButton.setToolTip(tr("完成后才能启动或附加 HNAUnlocker"))
        elif (setup := unlocker_setup_state())[0] == "install":
            # Not installed (never, or uninstalled): everything HNAUnlocker does waits for it, switch or not.
            self.chipMode, text = "setup", tr("HNAUnlocker 未安装 · 点击安装")
            self.unlockerButton.setToolTip(tr("在设置中安装 HNAUnlocker {version}").format(version=setup[1]))
        elif not (monitor.unlocker_enabled() if monitor is not None else cfg.get_value("hnaunlocker_enable", True)):
            # Turned off (also by Home's stop button): the label leads to the switch, it doesn't re-apply.
            self.chipMode, text = "options", tr("HNAUnlocker 未启用 · 点击前往设置")
            self.unlockerButton.setToolTip(tr("HNAUnlocker 设置"))
        elif monitor.unlocker_unconfirmed() if monitor is not None else unlocker_unconfirmed():
            # Installed and turned on, but its risks aren't confirmed: nothing touches the game until then.
            self.chipMode, text = "confirm", tr("HNAUnlocker 待确认 · 点击确认")
            self.unlockerButton.setToolTip(tr("确认使用风险后，助手才会通过 HNAUnlocker 修改游戏"))
        elif monitor is not None and monitor.unlocker_missing():
            self.chipMode, text = "attach", tr("HNAUnlocker 未应用 · 点击应用")
            self.unlockerButton.setToolTip(tr("游戏正在运行，但 HNAUnlocker 没有附加到游戏"))
        else:
            self.chipMode = "options"
            self.unlockerButton.setToolTip(tr("HNAUnlocker 设置"))
            try:
                text = unlocker_summary()
            except Exception as error:
                log.warning(f"读取 HNAUnlocker 设置失败：{error}")
                text = "HNAUnlocker"
            setup_state, version = setup
            if setup_state == "update":
                self.chipMode = "setup"
                text += " · " + tr("可更新到 {version}").format(version=version)
                self.unlockerButton.setToolTip(tr("HNAUnlocker {version} 可用，点击前往设置更新").format(version=version))
        self.unlockerButton.setEnabled(self.chipMode != "attaching")
        self.unlockerButton.setText(text)
        self.adjustSize()

    def retranslateUi(self):
        self.startButton.setText(tr("开始游戏"))
        self.unlockerButton.setToolTip(tr("HNAUnlocker 设置"))
        self.cancelButton.setToolTip(tr("取消启动"))
        self.stopUnlockerButton.setToolTip(tr("停止 HNAUnlocker 并还原游戏（游戏继续运行）"))
        if self.files is not None:
            self.showFiles(self.files)
        self.refresh()


class HomeInterface(QWidget):
    """The launcher home page. Panels are placed by hand so the art stays visible in the middle."""

    def __init__(self, window):
        super().__init__(window)
        self.setObjectName("launcherInterface")
        self.setStyleSheet("#launcherInterface { background: transparent; }")
        self._window = window
        self._pixmaps = {}
        self._content = None
        self.newsCard = NewsCard(self)
        self.launchPanel = LaunchPanel(self)
        self.toolbar = HomeToolbar(self)
        self.toolbar.setSocials((), {})
        self.refreshButton = self.toolbar.refreshButton

        self.loader = HomeContentLoader(self)
        self.loader.loaded.connect(self._loaded)
        self.refreshButton.clicked.connect(lambda: self.refreshContent(force=True))
        self.launchPanel.startButton.clicked.connect(self._startClicked)
        self.launchPanel.predownloadButton.clicked.connect(self._predownloadClicked)
        self.launchPanel.cancelButton.clicked.connect(self._cancelClicked)
        self.launchPanel.stopUnlockerButton.clicked.connect(lambda: self.monitor.stop_unlocker())
        self.launchPanel.unlockerButton.clicked.connect(self._unlockerClicked)
        from .content.game_files import service_for
        from .content.game_monitor import monitor_for
        self.files = service_for(window)
        self.files.changed.connect(self._filesChanged)
        self.monitor = monitor_for(window)
        self.monitor.changed.connect(self._filesChanged)
        from .content.hna_setup import updater_for
        self.launchPanel.updater = updater_for(window)
        self.launchPanel.updater.changed.connect(self._filesChanged)
        self.launchPanel.showFiles(self.files, self.monitor)
        home_background().changed.connect(self._backgroundChanged)

        self._source = None
        self._showCached(content_source())
        QTimer.singleShot(0, self.refreshContent)

    # ── Content ─────────────────────────────────────────────────────────────

    @staticmethod
    def _urls(content):
        return [content.background, *(banner.image for banner in content.banners)]

    def _showCached(self, source):
        """Switch to source (server, language): show its cached copy at once, if any."""
        self._source = source
        server, language = source
        cached = hoyoplay.load(server=server, language=language)
        if cached is not None:
            images = {url: hoyoplay.image_path(url) for url in self._urls(cached) if url}
            self._show(cached, {url: path for url, path in images.items() if os.path.isfile(path)})
        else:
            self._content = None
            self.newsCard.setContent(None, {})
            self.newsCard.setMessage(tr("正在获取游戏资讯…"))

    def sourceChanged(self):
        """The Server setting, the game path or the UI language changed: show that content instead."""
        source = content_source()
        if source != self._source:
            self._showCached(source)
            self.refreshContent()

    def refreshContent(self, force=False):
        if self.loader.start(force, self._source):
            self.refreshButton.setEnabled(False)

    @Slot(object)
    def _loaded(self, result):
        self.refreshButton.setEnabled(True)
        if getattr(result, "source", self._source) != self._source:
            # Finished for a server or language that's no longer selected: fetch the current one.
            QTimer.singleShot(0, self.refreshContent)
            return
        if result.error:
            log.info(f"主页内容：{result.error}")
        if result.content is None:
            self.newsCard.setMessage(tr("暂时无法获取游戏资讯，请检查网络后点击右上角刷新"))
            home_background().setOfficial("", "")
            return
        self._show(result.content, result.images)
        from .home.video import home_video
        home_video().setSource(result.video_path)
        if hasattr(self._window, "updateHomeVideo"):
            self._window.updateHomeVideo()

    def _show(self, content, images):
        self._content = content
        self._pixmaps = {url: QPixmap(path) for url, path in images.items()}
        self.newsCard.setContent(content, self._pixmaps)
        if not content.banners:
            self.newsCard.setMessage(tr("暂无活动横幅"))
        self.toolbar.setSocials(content.socials, self._pixmaps)
        self._place()
        home_background().setOfficial(images.get(content.background, ""), images.get(content.theme, ""))

    def _backgroundChanged(self):
        self._window.update()
        self.update()

    # ── Actions ─────────────────────────────────────────────────────────────

    def setStartEnabled(self, enabled):
        self.launchPanel.launchEnabled = enabled
        self.launchPanel.showFiles(self.files)

    def _filesChanged(self):
        self.launchPanel.showFiles(self.files)
        self._place()

    def _startClicked(self):
        mode = self.launchPanel.mode
        if mode == "pause":
            self.files.stop()
        elif mode == "end":
            self._window.endGame()
        elif mode == "update":
            self.files.update()
        elif mode == "install":
            self.files.startInstall()
        elif mode == "start":
            if self.monitor.unlocker_unconfirmed():
                self._confirmUnlocker()  # Either way the game starts: with HNAUnlocker, or directly.
            self._window.startGame()

    def startFromShortcut(self):
        """「启动游戏」快捷方式：大按钮显示「开始游戏」时和点它一样；否则不启动，只说明原因。"""
        self.launchPanel.showFiles(self.files, self.monitor)
        mode = self.launchPanel.mode
        if mode == "start":
            if self.launchPanel.startButton.isEnabled():
                self._startClicked()
            else:
                self._window.startGame()  # 按钮不可用时由它说明原因（HNAUnlocker 或游戏文件正忙等）
            return
        reasons = {
            "update": tr("游戏需要更新，请先在主页更新游戏"),
            "install": tr("还没有安装游戏，请先在主页安装游戏"),
            "pause": tr("正在下载游戏文件，完成后再启动游戏"),
        }
        from qfluentwidgets import InfoBar, InfoBarPosition
        if mode in reasons:
            InfoBar.warning(tr("没有启动游戏"), reasons[mode], isClosable=True, position=InfoBarPosition.TOP,
                            duration=6000, parent=self._window)
        else:  # launching, end, ending: the game is starting, running or closing
            InfoBar.info(tr("游戏已在运行"), tr("无需重复启动游戏"), isClosable=True, position=InfoBarPosition.TOP,
                         duration=4000, parent=self._window)

    def _cancelClicked(self):
        self.monitor.cancel_launch()

    def _unlockerClicked(self):
        if self.launchPanel.chipMode == "confirm":
            if self._confirmUnlocker() and self.monitor.unlocker_missing():
                self.monitor.attach()  # The game is already open: apply HNAUnlocker to it now.
        elif self.launchPanel.chipMode == "attach":
            self.monitor.attach()
        elif self.launchPanel.chipMode == "setup":
            from .navigation import navigate
            navigate(self._window, "setting:hnaunlocker_install")
        elif self.launchPanel.chipMode == "options":
            self._openUnlockerSettings()

    def _predownloadClicked(self):
        if self.files.kind == "predownload":
            self.files.stop()
        else:
            self.files.predownload()

    def _confirmUnlocker(self):
        """Ask once about HNAUnlocker's risks. A "no" turns HNAUnlocker off, so the label says so."""
        from .tools import risk_consent
        if risk_consent.confirm("hnaunlocker", self):
            self.refreshLaunchPanel()
            return True
        cfg.set_value("hnaunlocker_enable", False)
        self.refreshLaunchPanel()
        return False

    def _openUnlockerSettings(self):
        from .navigation import navigate
        navigate(self._window, "setting:hnaunlocker_enable")

    def refreshLaunchPanel(self):
        self.launchPanel.refresh()
        self._place()

    def retranslateUi(self):
        self.newsCard.retranslateUi()
        self.launchPanel.retranslateUi()
        self.toolbar.retranslateUi()
        self._place()
        self.sourceChanged()

    # ── Layout ──────────────────────────────────────────────────────────────

    def _place(self):
        width = min(360, max(260, self.width() - 2 * MARGIN))
        self.newsCard.setFixedWidth(width)
        self.newsCard.move(MARGIN, max(MARGIN, self.height() - self.newsCard.height() - MARGIN))
        self.launchPanel.adjustSize()
        panel = self.launchPanel.sizeHint()
        self.launchPanel.resize(panel)
        self.launchPanel.move(self.width() - panel.width() - MARGIN, self.height() - panel.height() - MARGIN)
        self.toolbar.move(self.width() - self.toolbar.width() - MARGIN, 12)

    def paintEvent(self, event):
        # HoYoPlay's theme overlay (logo and slogan on a transparent layer) fills the page, not the
        # window, so it never sits under the title bar or the sidebar.
        overlay = home_background().overlay(self.size())
        if overlay is not None:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(0, 0, overlay)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place()

    def showEvent(self, event):
        super().showEvent(event)
        self.files.sync()
        self.files.maybe_check()
        self.launchPanel.refresh()
        self._place()
        if content_source() != self._source:
            self.sourceChanged()
        elif hoyoplay.stale(self._content):
            self.refreshContent()
