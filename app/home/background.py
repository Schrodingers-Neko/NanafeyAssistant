"""The Home background: the official HoYoPlay art or the user's own image, plus a blurred copy.

The window paints the background behind its sidebar, title bar and the Home page; Home's glass panels
paint the matching part of the blurred copy under a tint, which looks like acrylic without needing the
system's acrylic effect. Scaled copies are cached per size, since painting happens on every repaint.
"""
import os

from PySide6.QtCore import QObject, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPixmap

from module.config import cfg
from module.logger import log

# Downscale factor for the cheap blur: shrink, then enlarge smoothly twice.
_BLUR_SHRINK = 24


def custom_path(config=None):
    path = (config or cfg).get_value("home_background_path") or ""
    return path if isinstance(path, str) and os.path.isfile(path) else ""


def _blur(image: QImage) -> QImage:
    small = image.scaled(max(1, image.width() // _BLUR_SHRINK), max(1, image.height() // _BLUR_SHRINK),
                         Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    middle = small.scaled(max(1, image.width() // 6), max(1, image.height() // 6),
                          Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return middle.scaled(image.size(), Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)


def cover_rect(source: QSize, target: QSize) -> QRect:
    """The part of an image of size source that fills target without distortion (centred crop)."""
    if source.isEmpty() or target.isEmpty():
        return QRect()
    scale = max(target.width() / source.width(), target.height() / source.height())
    width, height = round(target.width() / scale), round(target.height() / scale)
    return QRect((source.width() - width) // 2, (source.height() - height) // 2, width, height)


class HomeBackground(QObject):
    """Loads the background once and hands out size-matched sharp and blurred copies."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._official = ""
        self._source = ""
        self._image = QImage()
        self._sizes = {}
        self._theme = QImage()
        self._theme_path = ""
        self._overlay = None  # (size key, QPixmap)

    @property
    def available(self):
        return not self._image.isNull()

    @property
    def source(self):
        return self._source

    def setOfficial(self, path, theme=""):
        """The cached official image and its theme overlay (from the content refresh)."""
        self._official = path or ""
        if (theme or "") != self._theme_path:
            self._theme_path = theme or ""
            image = QImage(self._theme_path) if self._theme_path else QImage()
            self._theme = image if not image.isNull() else QImage()
            self._overlay = None
            self.changed.emit()
        self.reload()

    def overlay(self, size: QSize):
        """The theme overlay cover-scaled to size, only over the official background (a logo and slogan
        made for that art would look out of place on the user's own image). None otherwise."""
        if self._theme.isNull() or not self._official or self._source != self._official or size.isEmpty():
            return None
        key = (size.width(), size.height())
        if self._overlay is None or self._overlay[0] != key:
            crop = self._theme.copy(cover_rect(self._theme.size(), size))
            scaled = crop.scaled(size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self._overlay = (key, QPixmap.fromImage(scaled))
        return self._overlay[1]

    def reload(self):
        """Pick the custom image when one is set and readable, else the official one."""
        path = custom_path() or self._official
        if path == self._source and not self._image.isNull():
            return
        image = QImage(path) if path else QImage()
        if path and image.isNull():
            log.warning(f"无法读取主页背景图片：{path}")
            if path != self._official and self._official:
                path, image = self._official, QImage(self._official)
        self._source = path if not image.isNull() else ""
        self._image = image.convertToFormat(QImage.Format.Format_RGB32) if not image.isNull() else QImage()
        self._sizes.clear()
        self.changed.emit()

    def pixmaps(self, size: QSize):
        """(sharp, blurred) pixmaps exactly size big, or (None, None) without an image."""
        if self._image.isNull() or size.isEmpty():
            return None, None
        key = (size.width(), size.height())
        cached = self._sizes.get(key)
        if cached is None:
            crop = self._image.copy(cover_rect(self._image.size(), size))
            sharp = crop.scaled(size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            cached = (QPixmap.fromImage(sharp), QPixmap.fromImage(_blur(sharp)))
            self._sizes = {key: cached}  # Only the current window size is worth keeping.
        return cached


_instance = None


def home_background() -> HomeBackground:
    global _instance
    if _instance is None:
        _instance = HomeBackground()
    return _instance


def art_rect(window) -> QRect:
    """Where Home's art goes: right of the sidebar, from the very top of the window to the bottom.

    The sidebar column stays unpainted, so it shows the same Mica (or plain window colour) as on every
    other page. The glass panels use the same rectangle to line their blurred copy up with the art.
    """
    navigation = getattr(window, "navigationInterface", None)
    left = navigation.width() if navigation is not None else 0
    return QRect(left, 0, max(0, window.width() - left), window.height())


def paint_window_background(painter: QPainter, rect: QRect, *, dark: bool, title_height: int):
    """Paint the art (or the video frame) into rect, with a soft fade at the top for the window buttons."""
    from .video import home_video
    frame = home_video().frame
    sharp, _ = home_background().pixmaps(rect.size())
    if not frame.isNull():
        painter.drawImage(rect, frame, cover_rect(frame.size(), rect.size()))
    elif sharp is not None:
        painter.drawPixmap(rect.topLeft(), sharp)
    else:
        return False
    tint = QColor(0, 0, 0) if dark else QColor(255, 255, 255)
    top = QLinearGradient(QPoint(0, rect.top()), QPoint(0, rect.top() + title_height * 2))
    start = QColor(tint)
    start.setAlphaF(0.35 if dark else 0.45)
    end = QColor(tint)
    end.setAlphaF(0.0)
    top.setColorAt(0, start)
    top.setColorAt(1, end)
    painter.fillRect(QRect(rect.left(), rect.top(), rect.width(), title_height * 2), top)
    return True
