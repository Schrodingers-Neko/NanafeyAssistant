"""Glass panels, the banner carousel and the news list for the Home page."""
from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets import Action, RoundMenu, SegmentedWidget, TransparentToolButton, isDarkTheme, qconfig

from module.hna.content import POST_TYPES
from module.localization import tr

from .background import cover_rect, home_background

RADIUS = 12
POST_ROWS = 4
TAB_NAMES = {"POST_TYPE_ACTIVITY": "活动", "POST_TYPE_ANNOUNCE": "公告", "POST_TYPE_INFO": "资讯"}


def open_link(link):
    """Open an http(s) link in the browser; content links are filtered to http(s) when parsed."""
    if link and link.startswith(("http://", "https://")):
        QDesktopServices.openUrl(QUrl(link))


def text_color(alpha=1.0):
    color = QColor(255, 255, 255) if isDarkTheme() else QColor(0, 0, 0)
    color.setAlphaF(alpha)
    return color


class GlassPanel(QWidget):
    """Paints the blurred background behind itself under a tint: acrylic without the system effect."""

    def __init__(self, parent=None, radius=RADIUS):
        super().__init__(parent)
        self.radius = radius
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def _path(self):
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.radius, self.radius)
        return path

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = self._path()
        painter.setClipPath(path)
        window = self.window()
        from .background import art_rect
        area = art_rect(window)
        _, blurred = home_background().pixmaps(area.size())
        if blurred is not None:
            offset = self.mapTo(window, QPoint(0, 0)) - area.topLeft()
            painter.drawPixmap(QPoint(-offset.x(), -offset.y()), blurred)
        dark = isDarkTheme()
        tint = QColor(16, 16, 20) if dark else QColor(255, 255, 255)
        tint.setAlphaF(0.55 if dark else 0.62)
        painter.fillPath(path, tint)
        painter.setClipping(False)
        border = QColor(255, 255, 255) if dark else QColor(0, 0, 0)
        border.setAlphaF(0.14 if dark else 0.08)
        painter.setPen(QPen(border, 1))
        painter.drawPath(path)


class BannerView(QWidget):
    """Banner carousel: one image at a time, auto-advancing, with arrows on hover. Click opens the link."""

    INTERVAL_MS = 6000

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items = []  # (QPixmap, link)
        self._index = 0
        self._message = ""
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.timer = QTimer(self)
        self.timer.setInterval(self.INTERVAL_MS)
        self.timer.timeout.connect(self.next)
        self.prevButton = TransparentToolButton(FIF.LEFT_ARROW, self)
        self.nextButton = TransparentToolButton(FIF.RIGHT_ARROW, self)
        for button in (self.prevButton, self.nextButton):
            button.setFixedSize(28, 28)
            button.hide()
        self.prevButton.clicked.connect(self.previous)
        self.nextButton.clicked.connect(self.next)

    def setBanners(self, items):
        """items: [(QPixmap or None, link)]; banners whose image failed to load are skipped."""
        self._items = [(pixmap, link) for pixmap, link in items if pixmap is not None and not pixmap.isNull()]
        self._index = 0 if self._index >= len(self._items) else self._index
        if len(self._items) > 1:
            self.timer.start()
        else:
            self.timer.stop()
        self.update()

    def setMessage(self, text):
        self._message = text
        self.update()

    def count(self):
        return len(self._items)

    def currentIndex(self):
        return self._index

    def next(self):
        if self._items:
            self._index = (self._index + 1) % len(self._items)
            self.update()

    def previous(self):
        if self._items:
            self._index = (self._index - 1) % len(self._items)
            self.timer.start()  # A manual step restarts the countdown.
            self.update()

    def enterEvent(self, event):
        visible = len(self._items) > 1
        self.prevButton.setVisible(visible)
        self.nextButton.setVisible(visible)
        self.timer.stop()  # Don't move the banner from under the pointer.
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.prevButton.hide()
        self.nextButton.hide()
        if len(self._items) > 1:
            self.timer.start()
        super().leaveEvent(event)

    def resizeEvent(self, event):
        y = (self.height() - 28) // 2
        self.prevButton.move(8, y)
        self.nextButton.move(self.width() - 36, y)
        super().resizeEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._items:
            open_link(self._items[self._index][1])
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), RADIUS, RADIUS)
        painter.setClipPath(path)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 40))
        if self._items:
            pixmap = self._items[self._index][0]
            painter.drawPixmap(self.rect(), pixmap, cover_rect(pixmap.size(), self.size()))
            if len(self._items) > 1:
                self._paintDots(painter)
        elif self._message:
            painter.setPen(text_color(0.7))
            painter.drawText(self.rect().adjusted(16, 0, -16, 0), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                             self._message)

    def _paintDots(self, painter):
        size, gap = 6, 6
        total = len(self._items) * size + (len(self._items) - 1) * gap
        x = (self.width() - total) / 2
        y = self.height() - 14
        painter.setPen(Qt.PenStyle.NoPen)
        for index in range(len(self._items)):
            painter.setBrush(QColor(255, 255, 255, 235 if index == self._index else 110))
            painter.drawEllipse(QRectF(x, y, size, size))
            x += size + gap


class PostRow(QWidget):
    """One news item: elided title and date; click opens the link."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.link = ""
        self._hover = False
        self.setFixedHeight(30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(8)
        self.title = QLabel(self)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.date = QLabel(self)
        layout.addWidget(self.title, 1)
        layout.addWidget(self.date, 0)
        self._full = ""

    def setPost(self, post):
        self.link = post.link if post else ""
        self._full = post.title if post else ""
        self.date.setText(post.date if post else "")
        self.setVisible(post is not None)
        self.setToolTip(self._full)
        self._elide()
        self._style()

    def _style(self):
        color = text_color().name(QColor.NameFormat.HexArgb)
        muted = text_color(0.55).name(QColor.NameFormat.HexArgb)
        self.title.setStyleSheet(f"color: {color}; font-size: 13px; background: transparent;")
        self.date.setStyleSheet(f"color: {muted}; font-size: 12px; background: transparent;")

    def _elide(self):
        metrics = self.title.fontMetrics()
        self.title.setText(metrics.elidedText(self._full, Qt.TextElideMode.ElideRight, max(20, self.title.width())))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            open_link(self.link)
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        if self._hover and self.link:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(text_color(0.08))
            painter.drawRoundedRect(QRectF(self.rect()), 5, 5)


class NewsCard(GlassPanel):
    """Banner carousel on top, then activity / announcement / news tabs."""

    BANNER_HEIGHT = 155

    def __init__(self, parent=None):
        super().__init__(parent)
        self._content = None
        self._kind = POST_TYPES[0]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 10)
        layout.setSpacing(6)
        self.banner = BannerView(self)
        self.banner.setFixedHeight(self.BANNER_HEIGHT)
        layout.addWidget(self.banner)
        self.tabs = SegmentedWidget(self)
        for kind in POST_TYPES:
            self.tabs.addItem(kind, tr(TAB_NAMES[kind]), onClick=lambda checked=False, k=kind: self._showKind(k))
        tabs_row = QHBoxLayout()
        tabs_row.setContentsMargins(10, 4, 10, 0)
        tabs_row.addWidget(self.tabs)
        tabs_row.addStretch(1)
        layout.addLayout(tabs_row)
        self.rows = [PostRow(self) for _ in range(POST_ROWS)]
        rows = QVBoxLayout()
        rows.setContentsMargins(6, 0, 6, 0)
        rows.setSpacing(0)
        for row in self.rows:
            rows.addWidget(row)
        layout.addLayout(rows)
        self.empty = QLabel(self)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty)
        layout.addStretch(1)
        # Shown when the chosen server has no news yet and CN's is shown instead.
        self.note = QLabel(self)
        self.note.setContentsMargins(16, 0, 16, 0)
        self.note.hide()
        layout.addWidget(self.note)
        self.setFixedHeight(self.BANNER_HEIGHT + 6 + 36 + 6 + POST_ROWS * 30 + 10)
        self._showKind(self._kind)

    def retranslateUi(self):
        for kind in POST_TYPES:
            self.tabs.items[kind].setText(tr(TAB_NAMES[kind]))
        self._showKind(self._kind)
        self._updateNote()

    def _updateNote(self):
        fallback = bool(self._content is not None and self._content.fallback)
        self.note.setText(tr("国际服暂无资讯，显示国服内容") if fallback else "")
        self.note.setStyleSheet(f"color: {text_color(0.5).name(QColor.NameFormat.HexArgb)}; font-size: 12px; "
                                "background: transparent;")
        self.note.setVisible(fallback)

    def setContent(self, content, pixmaps):
        """content: HomeContent or None; pixmaps: url -> QPixmap."""
        self._content = content
        if content is not None:
            self.banner.setBanners([(pixmaps.get(banner.image), banner.link) for banner in content.banners])
            # Open on the first tab that has something to read.
            kind = next((k for k in POST_TYPES if content.posts_of(k)), self._kind)
            self._showKind(kind)
        else:
            self.banner.setBanners([])
            self._showKind(self._kind)
        self._updateNote()

    def setMessage(self, text):
        self.banner.setMessage(text)

    def _showKind(self, kind):
        self._kind = kind
        self.tabs.setCurrentItem(kind)
        posts = self._content.posts_of(kind) if self._content is not None else ()
        for index, row in enumerate(self.rows):
            row.setPost(posts[index] if index < len(posts) else None)
        self.empty.setText("" if posts else tr("暂无内容"))
        self.empty.setStyleSheet(f"color: {text_color(0.55).name(QColor.NameFormat.HexArgb)}; background: transparent;")
        self.empty.setVisible(not posts)



def tinted(pixmap, color):
    """The pixmap's shape in one color: official icons are white, made for a dark launcher bar."""
    result = QPixmap(pixmap.size())
    result.setDevicePixelRatio(pixmap.devicePixelRatio())
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.drawPixmap(0, 0, pixmap)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(result.rect(), color)
    painter.end()
    return result


class SocialButton(TransparentToolButton):
    """A toolbar button that can carry HoYoPlay's red dot (painted, so it follows the button)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.highlight = False

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.highlight:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#e81123"))
            painter.drawEllipse(QRectF(self.width() - 11, 4, 7, 7))


class HomeToolbar(GlassPanel):
    """Fufu-style round toolbar: refresh, the official social links, and redeem codes (placeholder)."""

    BUTTON = 36

    def __init__(self, parent=None):
        super().__init__(parent, radius=22)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(4, 4, 4, 4)
        self._layout.setSpacing(4)
        self.refreshButton = self._button(FIF.SYNC)
        self.redeemButton = self._button(FIF.TAG)
        self.redeemButton.setEnabled(False)
        self._socials = []
        self._items = ((), {})
        qconfig.themeChanged.connect(self._retint)
        self._layout.addWidget(self.refreshButton)
        self._layout.addWidget(self.redeemButton)
        self.retranslateUi()

    def _button(self, icon):
        button = TransparentToolButton(icon, self)
        button.setFixedSize(self.BUTTON, self.BUTTON)
        return button

    def retranslateUi(self):
        self.refreshButton.setToolTip(tr("刷新主页内容"))
        self.redeemButton.setToolTip(tr("兑换码提醒：游戏正式上线后提供"))

    def _retint(self, *_):
        self.setSocials(*self._items)

    def setSocials(self, socials, pixmaps):
        """socials: content.Social items; pixmaps: icon url -> QPixmap (missing icons are skipped)."""
        self._items = (socials, pixmaps)
        for button in self._socials:
            self._layout.removeWidget(button)
            button.deleteLater()
        self._socials = []
        for social in socials:
            pixmap = pixmaps.get(social.icon)
            if pixmap is None or pixmap.isNull():
                continue
            button = SocialButton(self)
            button.setFixedSize(self.BUTTON, self.BUTTON)
            button.setIcon(QIcon(tinted(pixmap, text_color(0.85))))
            button.setIconSize(QSize(22, 22))
            button.highlight = social.highlight
            lines = [link.title for link in social.links]
            if social.note:
                lines.append(social.note)
            button.setToolTip("\n".join(lines))
            if len(social.links) == 1:
                button.clicked.connect(lambda checked=False, link=social.links[0].link: open_link(link))
            else:
                button.clicked.connect(lambda checked=False, b=button, s=social: self._menu(b, s))
            # Social links sit between refresh and redeem codes, in the order HoYoPlay lists them.
            self._layout.insertWidget(1 + len(self._socials), button)
            self._socials.append(button)
        self.setFixedSize(self.BUTTON + 8, (2 + len(self._socials)) * (self.BUTTON + 4) + 4)

    def _menu(self, button, social):
        menu = RoundMenu(parent=self)
        for link in social.links:
            menu.addAction(Action(link.title, triggered=lambda checked=False, url=link.link: open_link(url)))
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))
