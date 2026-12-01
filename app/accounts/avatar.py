"""账号头像：登录了米游社就用米游社头像，否则是首字加渐变底色。颜色编号在添加账号时定下，不随顺序变化。"""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QWidget

from app.pages import style

GRADIENTS = (("#6cc0eb", "#2f7cbc"), ("#7c6be0", "#4fb3c6"), ("#e08a3c", "#d9546b"),
             ("#4fae8a", "#4a86cf"), ("#a772dc", "#d974a3"), ("#c2912f", "#5fa25a"))


_photo_source = None


def set_photo_source(source):
    """source(uid, server) -> QPixmap or None: the Miyoushe avatar linked to a game account (MainWindow sets it)."""
    global _photo_source
    _photo_source = source


def photo_for(uid, server="cn"):
    if _photo_source is None or not uid:
        return None
    try:
        return _photo_source(uid, server)
    except RuntimeError:  # The window that provided it has closed.
        return None


def initial(name):
    """「因缘师 · 主号」取「主」，没有分隔点就取第一个字。"""
    name = (name or "").strip()
    tail = name.replace("・", "·").rsplit("·", 1)[-1].strip() or name
    return tail[:1].upper() or "?"


def paint_avatar(painter, rect, color, name, *, faded=False, pixmap=None):
    """The account's photo (a Miyoushe / HoYoLAB avatar) in a circle, else its initial on a gradient."""
    rect = QRectF(rect)
    if pixmap is not None and not pixmap.isNull():
        from PySide6.QtGui import QPainterPath
        painter.save()
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        if faded:
            painter.setOpacity(0.55)
        path = QPainterPath()
        path.addEllipse(rect)
        painter.setClipPath(path)
        size = min(pixmap.width(), pixmap.height())
        source = QRectF((pixmap.width() - size) / 2, (pixmap.height() - size) / 2, size, size)
        painter.drawPixmap(rect, pixmap, source)
        painter.restore()
        return
    start, end = GRADIENTS[int(color or 0) % len(GRADIENTS)]
    gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
    gradient.setColorAt(0, QColor(start))
    gradient.setColorAt(1, QColor(end))
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if faded:
        painter.setOpacity(0.55)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(gradient)
    painter.drawEllipse(rect)
    painter.setPen(QColor(255, 255, 255))
    painter.setFont(style.strong(max(10, round(rect.height() * 0.42))))
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, initial(name))
    painter.restore()


class Avatar(QWidget):
    def __init__(self, size=32, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._color, self._name, self._faded = 0, "", False

    _pixmap = None

    def setAccount(self, color, name, *, faded=False, pixmap=None):
        self._color, self._name, self._faded, self._pixmap = color, name, faded, pixmap
        self.update()

    def paintEvent(self, event):
        paint_avatar(QPainter(self), QRectF(self.rect()), self._color, self._name, faded=self._faded,
                     pixmap=self._pixmap)
