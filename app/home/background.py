"""The Home background: the official HoYoPlay art, the user's own image or a folder of them (a slideshow),
plus a blurred copy.

The window paints the background behind its sidebar, title bar and the Home page; Home's glass panels
paint the matching part of the blurred copy under a tint, which looks like acrylic without needing the
system's acrylic effect. Scaled copies are cached per size, since painting happens on every repaint.
"""
import os
import random

from PySide6.QtCore import QObject, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPixmap

from module.config import cfg
from module.logger import log

# Downscale factor for the cheap blur: shrink, then enlarge smoothly twice.
_BLUR_SHRINK = 24
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
SLIDE_INTERVAL_MS = 5 * 60 * 1000  # A folder background shows its next picture every 5 minutes.


def folder_images(folder):
    """The pictures directly in folder, by name; [] when it can't be read."""
    try:
        names = sorted(os.listdir(folder), key=str.casefold)
    except OSError:
        return []
    paths = (os.path.join(folder, name) for name in names if name.lower().endswith(IMAGE_SUFFIXES))
    return [path for path in paths if os.path.isfile(path)]


def custom_path(config=None):
    """The user's own image, or a folder with pictures in it (a slideshow); "" means the official art."""
    path = (config or cfg).get_value("home_background_path") or ""
    if not isinstance(path, str) or not path:
        return ""
    if os.path.isfile(path) or os.path.isdir(path) and folder_images(path):
        return path
    return ""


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
        self._folder = ""  # The slideshow folder, its pictures and the one showing.
        self._slides = []
        self._slide = 0
        self._broken = set()  # Unreadable pictures, warned about once.
        self._timer = QTimer(self)
        self._timer.setInterval(SLIDE_INTERVAL_MS)
        self._timer.timeout.connect(self.next)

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

    def _candidates(self):
        """Images to try in order: the custom one (or the slideshow from its current picture on), then the
        official one."""
        custom = custom_path()
        if custom and os.path.isdir(custom):
            if custom != self._folder:
                self._folder, self._slides = custom, folder_images(custom)
                self._slide = random.randrange(len(self._slides)) if self._slides else 0  # A new start each launch.
            if len(self._slides) > 1 and not self._timer.isActive():
                self._timer.start()
            paths = self._slides[self._slide:] + self._slides[:self._slide]
        else:
            self._folder, self._slides = "", []
            self._timer.stop()
            paths = [custom] if custom else []
        return paths + [self._official] if self._official else paths

    def next(self):
        """Show the slideshow's next picture. Rescans the folder, so pictures added or removed count."""
        if not self._folder:
            return
        current = self._slides[self._slide] if self._slide < len(self._slides) else ""
        self._slides = folder_images(self._folder)
        index = self._slides.index(current) if current in self._slides else -1
        self._slide = (index + 1) % len(self._slides) if self._slides else 0
        self.reload()

    def reload(self):
        """Show the first readable image of _candidates(); nothing when none can be read."""
        path, image = "", QImage()
        for candidate in self._candidates():
            if candidate == self._source and not self._image.isNull():
                path, image = candidate, self._image
                break
            image = QImage(candidate)
            if not image.isNull():
                path = candidate
                break
            if candidate not in self._broken:
                self._broken.add(candidate)
                log.warning(f"无法读取主页背景图片：{candidate}")
        if path in self._slides:
            self._slide = self._slides.index(path)
        if path == self._source and not self._image.isNull():
            return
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
