"""账号头像：关联了米游社就用米游社头像（右下角带「米」标记），否则是首字加渐变底色。颜色编号在添加账号时定下，不随顺序变化。"""
from dataclasses import dataclass

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import QWidget

from app.pages import style

GRADIENTS = (("#6cc0eb", "#2f7cbc"), ("#7c6be0", "#4fb3c6"), ("#e08a3c", "#d9546b"),
             ("#4fae8a", "#4a86cf"), ("#a772dc", "#d974a3"), ("#c2912f", "#5fa25a"))
MIYOUSHE_BLUE = "#3694d5"


@dataclass(frozen=True)
class Linked:
    """What a game account's Miyoushe / HoYoLAB link adds to it."""
    passport_id: str
    nickname: str = ""
    photo: object = None        # QPixmap, once downloaded
    level: int = 0
    region_name: str = ""
    expired: bool = False
    pendant: object = None      # The Miyoushe avatar frame (QPixmap), if the user wears one


_link_source = None


def set_link_source(source):
    """source(uid, server) -> Linked or None (MainWindow sets it from its PassportModel)."""
    global _link_source
    _link_source = source


def linked(uid, server="cn"):
    if _link_source is None or not uid:
        return None
    try:
        return _link_source(str(uid), server)
    except RuntimeError:  # The window that provided it has closed.
        return None


def photo_for(uid, server="cn"):
    link = linked(uid, server)
    return link.photo if link is not None else None


def initial(name):
    """「因缘师 · 主号」取「主」，没有分隔点就取第一个字。"""
    name = (name or "").strip()
    tail = name.replace("・", "·").rsplit("·", 1)[-1].strip() or name
    return tail[:1].upper() or "?"


def paint_badge(painter, rect):
    """The small 米 mark at an avatar's bottom right: this account is linked to Miyoushe."""
    rect = QRectF(rect)
    size = max(17.0, rect.width() * 0.36)
    outer = QRectF(rect.right() - size + 3, rect.bottom() - size + 3, size, size)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setOpacity(1.0)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(style.card())  # A ring in the card colour separates the badge from the photo.
    painter.drawEllipse(outer)
    inner = outer.adjusted(1.5, 1.5, -1.5, -1.5)
    painter.setBrush(QColor(MIYOUSHE_BLUE))
    painter.drawEllipse(inner)
    painter.setPen(QColor(255, 255, 255))
    painter.setFont(style.strong(max(9, round(inner.height() * 0.68))))
    painter.drawText(inner, Qt.AlignmentFlag.AlignCenter, "米")
    painter.restore()


# Miyoushe draws a frame a third wider than the photo it surrounds: the photo fills the middle 3/4.
PENDANT_PHOTO = 0.75


def paint_avatar(painter, rect, color, name, *, faded=False, pixmap=None, badge=False, pendant=None):
    """The account's photo (a Miyoushe / HoYoLAB avatar) in a circle, else its initial on a gradient.
    With a pendant (avatar frame), the photo shrinks to the middle of rect and the frame fills rect."""
    rect = QRectF(rect)
    if pendant is not None and not pendant.isNull():
        margin = rect.width() * (1 - PENDANT_PHOTO) / 2
        paint_avatar(painter, rect.adjusted(margin, margin, -margin, -margin), color, name, faded=faded, pixmap=pixmap)
        painter.save()
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        if faded:
            painter.setOpacity(0.55)
        painter.drawPixmap(rect, pendant, QRectF(pendant.rect()))
        painter.restore()
        if badge:
            paint_badge(painter, rect.adjusted(margin / 2, margin / 2, -margin / 2, -margin / 2))
        return
    painter.save()
    painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    if faded:
        painter.setOpacity(0.55)
    if pixmap is not None and not pixmap.isNull():
        path = QPainterPath()
        path.addEllipse(rect)
        painter.setClipPath(path)
        size = min(pixmap.width(), pixmap.height())
        source = QRectF((pixmap.width() - size) / 2, (pixmap.height() - size) / 2, size, size)
        painter.drawPixmap(rect, pixmap, source)
        painter.setClipping(False)
    else:
        start, end = GRADIENTS[int(color or 0) % len(GRADIENTS)]
        gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
        gradient.setColorAt(0, QColor(start))
        gradient.setColorAt(1, QColor(end))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawEllipse(rect)
        painter.setPen(QColor(255, 255, 255))
        painter.setFont(style.strong(max(10, round(rect.height() * 0.42))))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, initial(name))
    painter.restore()
    if badge:
        paint_badge(painter, rect)


def paint_ghost(painter, rect):
    """A dashed circle with a plus: a character Miyoushe found that isn't saved as an account yet."""
    rect = QRectF(rect).adjusted(1, 1, -1, -1)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = style.stroke(style.faint(), 1.3)
    pen.setStyle(Qt.PenStyle.DashLine)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(rect)
    c = rect.center()
    arm = rect.width() * 0.2
    painter.setPen(style.stroke(style.faint(), 1.4))
    painter.drawLine(c.x() - arm, c.y(), c.x() + arm, c.y())
    painter.drawLine(c.x(), c.y() - arm, c.x(), c.y() + arm)
    painter.restore()


class Avatar(QWidget):
    def __init__(self, size=32, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._color, self._name, self._faded, self._pixmap, self._badge = 0, "", False, None, False
        self._pendant = None

    def setAccount(self, color, name, *, faded=False, pixmap=None, badge=False, pendant=None):
        self._color, self._name, self._faded, self._pixmap, self._badge = color, name, faded, pixmap, badge
        self._pendant = pendant
        self.update()

    def paintEvent(self, event):
        inset = 2 if self._badge else 0  # Room for the badge inside the widget.
        paint_avatar(QPainter(self), QRectF(self.rect()).adjusted(0, 0, -inset, -inset), self._color, self._name,
                     faded=self._faded, pixmap=self._pixmap, badge=self._badge, pendant=self._pendant)
