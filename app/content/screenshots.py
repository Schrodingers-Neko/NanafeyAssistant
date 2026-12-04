"""Game screenshots (PLAN.md, M6): the capture hotkey and the gallery on the Tools page.

`ScreenshotHotkey` belongs to the main window. With Settings → 快捷键 → 游戏截图 turned on, the key
(`hotkey_screenshot`, F12 by default) captures the game window while the game runs, in the background,
and the tray says so with a small copy of the picture (the window stays out of the game's way); clicking
that notice opens the gallery. The gallery shows the
screenshot folder newest first; thumbnails load off the GUI thread.
"""
import os
import sys

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon, QImage, QImageReader, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem, QSystemTrayIcon
from qfluentwidgets import (BodyLabel, CaptionLabel, FluentIcon, MessageBoxBase, PushButton, SubtitleLabel,
                            TransparentToolButton)

from app.pages.common import secondary
from module.config import cfg
from module.hna import screenshot
from module.localization import tr
from module.logger import log

ENABLE_KEY = "screenshot_hotkey_enable"
HOTKEY_KEY = "hotkey_screenshot"
THUMB = QSize(240, 135)
NOTICE = QSize(96, 96)          # The picture in the tray notice (Windows shows it as the notice's icon)
TRAY_OWNER = "trayMessageOwner"  # Which feature showed the tray's latest notice, so a click goes to it


def show_tray_message(tray, title, text, icon, msecs, owner=""):
    """Every tray notice goes through here: a click on the notice is handled by `owner` (if any)."""
    tray.setProperty(TRAY_OWNER, owner)
    tray.showMessage(title, text, icon, msecs)


def _notice_image(path):
    """A small copy of the saved picture for the tray notice (read off the GUI thread)."""
    reader = QImageReader(path)
    size = reader.size()
    if size.isValid():
        reader.setScaledSize(size.scaled(NOTICE, Qt.AspectRatioMode.KeepAspectRatio))
    return reader.read()


class _Signals(QObject):
    done = Signal(object)
    image = Signal(str, QImage)


class _Capture(QRunnable):
    def __init__(self, target):
        super().__init__()
        self.target = target
        self.signals = _Signals()

    def run(self):
        image = QImage()
        try:
            result = screenshot.capture(self.target)
            if result[0]:
                image = _notice_image(result[0])
        except Exception as error:  # Must report back, or the hotkey stays busy.
            log.warning(f"截图失败：{type(error).__name__}: {error}")
            result = (None, "failed")
        try:
            self.signals.done.emit((*result, image))
        except RuntimeError:
            pass


class ScreenshotHotkey(QObject):
    pressed = Signal()
    captured = Signal(str)      # The saved picture's path

    def __init__(self, window, monitor):
        super().__init__(window)
        self.window, self.monitor = window, monitor
        self._handle = None
        self._job = None
        self.pressed.connect(self.capture)
        self.reload()
        window.destroyed.connect(lambda *_: self._unregister())

    def _unregister(self):
        if self._handle is not None:
            try:
                import keyboard
                keyboard.remove_hotkey(self._handle)
            except Exception:
                pass
            self._handle = None

    def reload(self):
        """Register the key again after the switch or the key changed."""
        self._unregister()
        if sys.platform != "win32" or not cfg.get_value(ENABLE_KEY, False):
            return
        key = str(cfg.get_value(HOTKEY_KEY, "f12") or "f12").lower()
        try:
            import keyboard
            # The callback runs on keyboard's thread; the signal brings it to the GUI thread.
            self._handle = keyboard.add_hotkey(key, self.pressed.emit, suppress=False)
        except Exception as error:
            log.warning(f"注册截图快捷键失败（{key}）：{error}")

    @Slot()
    def capture(self):
        if self._job is not None or not self.monitor.running:
            return
        self._job = _Capture(screenshot.folder(cfg))
        self._job.signals.done.connect(self._done)
        QThreadPool.globalInstance().start(self._job)

    def _done(self, result):
        self._job = None
        path, reason, image = result
        if path:
            log.info(f"已保存游戏截图：{path}")
            icon = (QIcon(QPixmap.fromImage(image)) if not image.isNull()
                    else QSystemTrayIcon.MessageIcon.Information)
            self._tell(tr("已保存截图"), tr("{name} · 点击打开截图库").format(name=os.path.basename(path)),
                       icon, owner="screenshot")
            self.captured.emit(path)
        else:
            text = {"no_game": tr("没有找到游戏窗口"), "folder": tr("无法写入截图文件夹，请在设置中换一个文件夹")}.get(
                reason, tr("游戏画面没能截取，请把游戏切到窗口化或无边框后再试"))
            log.warning(f"截图失败：{text}")
            self._tell(tr("截图失败"), text, QSystemTrayIcon.MessageIcon.Warning)

    def _tell(self, title, text, icon=QSystemTrayIcon.MessageIcon.Information, owner=""):
        tray = getattr(self.window, "tray_icon", None)
        if isinstance(tray, QSystemTrayIcon) and tray.isVisible():
            if tray is not getattr(self, "_tray", None):
                self._tray = tray
                tray.messageClicked.connect(self._noticeClicked)
            show_tray_message(tray, title, text, icon, 4000, owner)

    @Slot()
    def _noticeClicked(self):
        tray = self.sender() or getattr(self, "_tray", None)
        if tray is None or tray.property(TRAY_OWNER) != "screenshot":
            return  # Another feature's notice.
        tray.setProperty(TRAY_OWNER, "")
        QTimer.singleShot(0, self, self.openGallery)  # Not from inside the tray's own signal.

    def openGallery(self):
        """Bring the window up and show the gallery (or refresh the one that's open)."""
        show = getattr(self.window, "_show_main_window", None)
        if show is not None:
            show()
        gallery = getattr(self, "_gallery", None)
        if gallery is not None:
            try:
                if gallery.isVisible():
                    gallery.load()
                    return
            except RuntimeError:
                pass
        self._gallery = GalleryDialog(self.window)
        try:
            self._gallery.exec()
        finally:
            self._gallery = None


def hotkey_for(window, monitor):
    service = getattr(window, "screenshotHotkey", None)
    if not isinstance(service, ScreenshotHotkey):
        service = ScreenshotHotkey(window, monitor)
        try:
            window.screenshotHotkey = service
        except AttributeError:
            pass
    return service


# ── Gallery ────────────────────────────────────────────────────────────────────────────────────────

class _Thumbnails(QRunnable):
    """Reads small versions of the pictures, newest first, one signal per picture."""

    def __init__(self, paths):
        super().__init__()
        self.paths = paths
        self.cancelled = False
        self.signals = _Signals()

    def run(self):
        for path in self.paths:
            if self.cancelled:
                return
            reader = QImageReader(path)
            size = reader.size()
            if size.isValid():
                reader.setScaledSize(size.scaled(THUMB, Qt.AspectRatioMode.KeepAspectRatio))
            image = reader.read()
            if image.isNull():
                continue
            try:
                self.signals.image.emit(path, image)
            except RuntimeError:
                return


class GalleryDialog(MessageBoxBase):
    def __init__(self, parent):
        super().__init__(parent)
        self.folder = screenshot.folder(cfg)
        self.titleLabel = SubtitleLabel(tr("截图库"), self.widget)
        self.folderLabel = secondary(CaptionLabel(self.folder, self.widget))
        self.openButton = PushButton(FluentIcon.FOLDER, tr("打开文件夹"), self.widget)
        self.openButton.clicked.connect(self.openFolder)
        self.refreshButton = TransparentToolButton(FluentIcon.SYNC, self.widget)
        self.refreshButton.setToolTip(tr("刷新"))
        self.refreshButton.clicked.connect(self.load)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(self.titleLabel)
        head.addWidget(self.folderLabel, 1, Qt.AlignmentFlag.AlignBottom)
        head.addWidget(self.refreshButton)
        head.addWidget(self.openButton)
        self.list = QListWidget(self.widget)
        self.list.setViewMode(QListView.ViewMode.IconMode)
        self.list.setIconSize(THUMB)
        self.list.setGridSize(QSize(THUMB.width() + 16, THUMB.height() + 34))
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setUniformItemSizes(True)
        self.list.setWordWrap(False)
        self.list.setStyleSheet("QListWidget { background: transparent; border: none; }")
        self.list.itemActivated.connect(self._open)
        self.emptyLabel = secondary(BodyLabel(self.widget))
        self.emptyLabel.setWordWrap(True)
        self.emptyLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.viewLayout.addLayout(head)
        self.viewLayout.addWidget(self.list, 1)
        self.viewLayout.addWidget(self.emptyLabel)
        self.widget.setMinimumSize(900, 560)
        self.yesButton.hide()
        self.cancelButton.setText(tr("关闭"))
        self._loader = None
        self.paths = []
        self.load()

    def load(self):
        if self._loader is not None:
            self._loader.cancelled = True
        self.list.clear()
        self.paths = screenshot.images(self.folder)
        self._items = {}
        for path in self.paths:
            item = QListWidgetItem(os.path.basename(path))
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setToolTip(path)
            self.list.addItem(item)
            self._items[path] = item
        enabled = cfg.get_value(ENABLE_KEY, False)
        key = str(cfg.get_value(HOTKEY_KEY, "f12")).upper()
        self.emptyLabel.setText(
            tr("还没有截图。游戏运行时按 {key} 截图（设置 → 快捷键 → 游戏截图）").format(key=key) if enabled else
            tr("还没有截图。可以在「设置 → 快捷键 → 游戏截图」打开截图快捷键"))
        self.emptyLabel.setVisible(not self.paths)
        self.list.setVisible(bool(self.paths))
        if self.paths:
            self._loader = _Thumbnails(list(self.paths))
            self._loader.signals.image.connect(self._thumbnail)
            QThreadPool.globalInstance().start(self._loader)

    @Slot(str, QImage)
    def _thumbnail(self, path, image):
        item = self._items.get(path)
        if item is not None:
            item.setIcon(QIcon(QPixmap.fromImage(image)))

    def openFolder(self):
        os.makedirs(self.folder, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.folder))

    def _open(self, item):
        viewer = ViewerDialog(self.window(), self.paths, self.paths.index(item.data(Qt.ItemDataRole.UserRole)))
        viewer.exec()
        if viewer.deleted:
            self.load()

    def reject(self):
        if self._loader is not None:
            self._loader.cancelled = True
        super().reject()


class ViewerDialog(MessageBoxBase):
    """One picture, large: previous / next, copy, show in folder, delete (to the Recycle Bin)."""

    def __init__(self, parent, paths, index):
        super().__init__(parent)
        self.paths, self.index = list(paths), index
        self.deleted = False
        self.nameLabel = BodyLabel(self.widget)
        self.imageLabel = QLabel(self.widget)
        self.imageLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.imageLabel.setMinimumSize(960, 540)
        self.prevButton = TransparentToolButton(FluentIcon.LEFT_ARROW, self.widget)
        self.nextButton = TransparentToolButton(FluentIcon.RIGHT_ARROW, self.widget)
        self.copyButton = PushButton(FluentIcon.COPY, tr("复制"), self.widget)
        self.showButton = PushButton(FluentIcon.FOLDER, tr("在文件夹中显示"), self.widget)
        self.deleteButton = PushButton(FluentIcon.DELETE, tr("删除"), self.widget)
        self.prevButton.clicked.connect(lambda: self.step(-1))
        self.nextButton.clicked.connect(lambda: self.step(1))
        self.copyButton.clicked.connect(self.copy)
        self.showButton.clicked.connect(self.showInFolder)
        self.deleteButton.clicked.connect(self.delete)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        bar.addWidget(self.prevButton)
        bar.addWidget(self.nextButton)
        bar.addWidget(self.nameLabel, 1)
        bar.addWidget(self.copyButton)
        bar.addWidget(self.showButton)
        bar.addWidget(self.deleteButton)
        self.viewLayout.addWidget(self.imageLabel, 1)
        self.viewLayout.addLayout(bar)
        self.yesButton.hide()
        self.cancelButton.setText(tr("关闭"))
        self.show_current()

    def path(self):
        return self.paths[self.index] if 0 <= self.index < len(self.paths) else ""

    def show_current(self):
        path = self.path()
        self.nameLabel.setText(os.path.basename(path))
        pixmap = QPixmap(path)
        if not pixmap.isNull():
            pixmap = pixmap.scaled(self.imageLabel.minimumSize(), Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
        self.imageLabel.setPixmap(pixmap)
        self.prevButton.setEnabled(self.index > 0)
        self.nextButton.setEnabled(self.index < len(self.paths) - 1)
        for button in (self.copyButton, self.showButton, self.deleteButton):
            button.setEnabled(bool(path))

    def step(self, delta):
        self.index = max(0, min(len(self.paths) - 1, self.index + delta))
        self.show_current()

    def copy(self):
        image = QImage(self.path())
        if not image.isNull():
            QGuiApplication.clipboard().setImage(image)

    def showInFolder(self):
        path = self.path()
        if sys.platform == "win32" and path:
            import subprocess
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        elif path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    def delete(self):
        path = self.path()
        if path and screenshot.to_recycle_bin(path):
            self.deleted = True
            del self.paths[self.index]
            if not self.paths:
                self.reject()
                return
            self.index = min(self.index, len(self.paths) - 1)
            self.show_current()
        elif path:
            log.warning(f"无法删除截图：{path}")
