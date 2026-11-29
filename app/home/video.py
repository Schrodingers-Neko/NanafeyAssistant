"""Optional video background for Home (Settings → Appearance → Dynamic background, off by default).

QtMultimedia decodes HoYoPlay's WebM into frames; the window paints the latest frame where the still
image would go. It loops without sound, plays only while Home is showing and the window is visible, and
falls back to the still image on any playback error. QtMultimedia is imported only when it's turned on.
"""
from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QImage

from module.logger import log


class HomeVideo(QObject):
    frameReady = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._player = None
        self._sink = None
        self._frame = QImage()
        self._path = ""
        self._active = False
        self.failed = False

    @property
    def frame(self) -> QImage:
        """The latest frame, or a null image when the still background should be painted."""
        return self._frame

    def setSource(self, path):
        path = path or ""
        if path == self._path:
            return
        self._path = path
        self.failed = False
        if self._player is not None:
            self._player.stop()
            self._player.setSource(QUrl.fromLocalFile(path) if path else QUrl())
        self._clear()
        self._sync()

    def setActive(self, active):
        """Play when active (Home visible, window shown, setting on), pause otherwise."""
        if active != self._active:
            self._active = active
            self._sync()

    def stop(self):
        """Turned off: release the decoder and go back to the still image."""
        self._active = False
        if self._player is not None:
            self._player.stop()
        self._clear()

    def _ensurePlayer(self):
        if self._player is not None:
            return True
        try:
            from PySide6.QtMultimedia import QMediaPlayer, QVideoSink
        except ImportError as error:
            log.warning(f"无法加载视频组件，主页使用静态背景：{error}")
            self.failed = True
            return False
        self._player = QMediaPlayer(self)
        self._sink = QVideoSink(self)
        self._player.setVideoOutput(self._sink)  # No audio output: the background plays silently.
        self._player.setLoops(QMediaPlayer.Loops.Infinite)
        self._player.errorOccurred.connect(self._error)
        self._sink.videoFrameChanged.connect(self._onFrame)
        self._player.setSource(QUrl.fromLocalFile(self._path))
        return True

    def _sync(self):
        if not self._active or not self._path or self.failed:
            if self._player is not None:
                self._player.pause()
            return
        if self._ensurePlayer():
            self._player.play()

    def _onFrame(self, frame):
        if not self._active:
            return
        image = frame.toImage()
        if not image.isNull():
            self._frame = image
            self.frameReady.emit()

    def _error(self, error, message=""):
        log.warning(f"主页视频背景播放失败，改用静态背景：{message or error}")
        self.failed = True
        if self._player is not None:
            self._player.stop()
        self._clear()

    def _clear(self):
        if not self._frame.isNull():
            self._frame = QImage()
            self.frameReady.emit()


_instance = None


def home_video() -> HomeVideo:
    global _instance
    if _instance is None:
        _instance = HomeVideo()
    return _instance
