"""Sign in to Miyoushe or HoYoLAB (PLAN.md, M5 step 1, "Sign-in methods").

One dialog, the server as tabs (米游社 · 国服 / HoYoLAB · 国际服) and, for Miyoushe, the method (扫码 / 短信验证码).
Every method ends in an stoken; the sign-in is saved as soon as it's confirmed and PassportModel loads the
profile and roles in the background. When a request asks for a captcha, `CaptchaFlow` opens a one-shot page
in the user's own browser (module.hoyo.captcha) and waits for the answer off the GUI thread.

The QR code is made and checked off the GUI thread; an expired code is replaced up to MAX_REFRESH times.
"""
import io

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QStackedWidget, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, CaptionLabel, FluentIcon, MessageBoxBase, PushButton, SegmentedWidget,
                            SubtitleLabel)

from app.pages.common import secondary, style_primary
from module.hoyo import captcha, client
from module.localization import tr

QR_SIZE = 220
POLL_MS = 2000
MAX_REFRESH = 3
ERROR_COLOR = "#c42b1c"


def qr_pixmap(text, size=QR_SIZE):
    import qrcode
    image = qrcode.make(text, border=2)
    data = io.BytesIO()
    image.save(data, format="PNG")
    pixmap = QPixmap()
    pixmap.loadFromData(data.getvalue(), "PNG")
    return pixmap.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation)


class _Signals(QObject):
    done = Signal(object, object)


class _Call(QRunnable):
    def __init__(self, work):
        super().__init__()
        self.work = work
        self.signals = _Signals()

    def run(self):
        try:
            result, error = self.work(), None
        except Exception as caught:  # Reported to the page; client errors never carry secrets.
            result, error = None, caught
        try:
            self.signals.done.emit(result, error)
        except RuntimeError:
            pass


class _Calls:
    """Background calls that report back on the GUI thread, kept alive until they do."""

    def __init__(self):
        self._calls = set()

    def run(self, work, done):
        call = _Call(work)
        call.signals.done.connect(done)
        call.signals.done.connect(lambda *_args, call=call: self._calls.discard(call))
        self._calls.add(call)
        QThreadPool.globalInstance().start(call)


class CaptchaFlow(QObject):
    """Solve an `x-rpc-aigis` captcha in the user's browser. done(header or None) on the GUI thread."""
    finished = Signal(object)

    def __init__(self, parent=None, *, open_url=None, language="zh_CN"):
        super().__init__(parent)
        self._open = open_url or (lambda url: QDesktopServices.openUrl(QUrl(url)))
        self._language = language
        self._calls = _Calls()
        self.page = None
        self.cancelled = False

    def start(self, raw_aigis, *, oversea=False):
        """False when the header can't be read (then there's nothing to solve)."""
        challenge = captcha.parse_aigis(raw_aigis, oversea=oversea)
        if challenge is None:
            return False
        self.cancelled = False
        self.page = captcha.CaptchaPage(challenge, language=self._language)
        page = self.page
        self._open(page.url)

        def work():
            result = page.wait(cancelled=lambda: self.cancelled)
            return captcha.aigis_answer(challenge, result) if result else None
        self._calls.run(work, lambda header, _error: self.finished.emit(header))
        return True

    def reopen(self):
        if self.page is not None:
            self._open(self.page.url)

    def cancel(self):
        self.cancelled = True


class QrPage(QWidget):
    """Scan with the Miyoushe app. confirmed(tokens) once the phone confirms."""
    confirmed = Signal(object)

    def __init__(self, model, parent=None, *, send=client.default_send):
        super().__init__(parent)
        self.model, self._send = model, send
        self.device = model.store.device()
        self.qr = None
        self.refreshes = 0
        self.polling = False
        self.creating = False
        self.done_ = False
        self._calls = _Calls()
        self.textLabel = secondary(BodyLabel(tr("用米游社 App 扫描二维码，并在手机上确认登录。"), self))
        self.textLabel.setWordWrap(True)
        self.qrLabel = QLabel(self)
        self.qrLabel.setFixedSize(QR_SIZE, QR_SIZE)
        self.qrLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qrLabel.setStyleSheet("QLabel { background: white; border-radius: 8px; }")
        self.statusLabel = CaptionLabel(self)
        self.statusLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.statusLabel.setWordWrap(True)
        self.retryButton = PushButton(FluentIcon.SYNC, tr("重新获取二维码"), self)
        self.retryButton.clicked.connect(self.restart)
        self.retryButton.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self.textLabel)
        layout.addWidget(self.qrLabel, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self.statusLabel)
        layout.addWidget(self.retryButton, 0, Qt.AlignmentFlag.AlignHCenter)
        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self._poll)

    def _status(self, text, *, error=False):
        self.statusLabel.setText(text)
        self.statusLabel.setStyleSheet(f"color: {ERROR_COLOR};" if error else "")

    def start(self):
        if self.qr is None and not self.done_ and not self.creating:
            self._create()
        elif self.qr is not None and not self.done_:
            self.timer.start()

    def stop(self):
        self.timer.stop()

    def restart(self):
        self.refreshes = 0
        self._create()

    @Slot()
    def _create(self):
        self.timer.stop()
        self.retryButton.hide()
        self.qrLabel.clear()
        self._status(tr("正在获取二维码…"))
        self.creating = True
        device, send = self.device, self._send
        self._calls.run(lambda: client.create_qr(device, send=send), self._created)

    def _created(self, qr, error):
        self.creating = False
        if self.done_:
            return
        if error is not None:
            self._status(tr("无法获取二维码：{error}").format(error=error), error=True)
            self.retryButton.show()
            return
        self.qr = qr
        self.qrLabel.setPixmap(qr_pixmap(qr.url))
        self._status(tr("请用米游社 App 扫码"))
        self.timer.start()

    @Slot()
    def _poll(self):
        if self.polling or self.qr is None or self.done_:
            return
        self.polling = True
        device, qr, send = self.device, self.qr, self._send
        self._calls.run(lambda: client.poll_qr(device, qr, send=send), self._polled)

    def _polled(self, status, error):
        self.polling = False
        if self.done_:
            return
        if error is not None:
            self.timer.stop()
            self._status(tr("查询扫码状态失败：{error}").format(error=error), error=True)
            self.retryButton.show()
            return
        if status.state == "scanned":
            self._status(tr("已扫码，请在手机上确认登录"))
        elif status.state == "expired":
            self.refreshes += 1
            if self.refreshes <= MAX_REFRESH:
                self._create()
            else:
                self.timer.stop()
                self._status(tr("二维码已过期"), error=True)
                self.retryButton.show()
        elif status.state == "confirmed":
            self.timer.stop()
            self.done_ = True
            self.confirmed.emit(status.tokens)

    def failed(self, text):
        """Saving the sign-in failed after it was confirmed."""
        self._status(text, error=True)


class SoonPage(QWidget):
    """A method that's planned and not built yet (PLAN.md says when)."""

    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.label = secondary(BodyLabel(text, self))
        self.label.setWordWrap(True)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 40, 0, 40)
        layout.addWidget(self.label)


class PassportSignInDialog(MessageBoxBase):
    signedIn = Signal(object)   # The saved Passport

    def __init__(self, model, parent, *, send=client.default_send, server="cn", method="qr"):
        super().__init__(parent)
        self.model = model
        self.titleLabel = SubtitleLabel(tr("登录米游社 / HoYoLAB"), self.widget)
        self.introLabel = secondary(CaptionLabel(
            tr("登录后会显示你的头像和昵称，并按 UID 找到你在《崩坏：因缘精灵》的角色。只保存登录凭据，不保存密码或手机号。"),
            self.widget))
        self.introLabel.setWordWrap(True)
        self.serverTabs = SegmentedWidget(self.widget)
        self.serverTabs.addItem("cn", tr("米游社（国服）"))
        self.serverTabs.addItem("global", tr("HoYoLAB（国际服）"))
        self.methodTabs = SegmentedWidget(self.widget)
        self.methodTabs.addItem("qr", tr("扫码"))
        self.methodTabs.addItem("sms", tr("短信验证码"))
        tabs = QHBoxLayout()
        tabs.setSpacing(12)
        tabs.addWidget(self.serverTabs)
        tabs.addStretch(1)
        tabs.addWidget(self.methodTabs)
        self.stack = QStackedWidget(self.widget)
        self.qrPage = QrPage(model, self.stack, send=send)
        self.qrPage.confirmed.connect(self._confirmed)
        self.smsPage = SoonPage(tr("短信验证码登录即将支持。现在可以先用米游社 App 扫码登录。"), self.stack)
        self.hoyolabPage = SoonPage(tr("HoYoLAB 登录即将支持（账号和密码）。国际服的角色要等《崩坏：因缘精灵》国际服上线后才会出现。"),
                                    self.stack)
        self.pages = {("cn", "qr"): self.qrPage, ("cn", "sms"): self.smsPage, ("global", ""): self.hoyolabPage}
        for page in (self.qrPage, self.smsPage, self.hoyolabPage):
            self.stack.addWidget(page)
        self.viewLayout.addWidget(self.titleLabel)
        self.viewLayout.addWidget(self.introLabel)
        self.viewLayout.addLayout(tabs)
        self.viewLayout.addWidget(self.stack)
        self.widget.setMinimumWidth(480)
        self.yesButton.hide()                 # The pages built so far have no "sign in" button of their own.
        style_primary(self.yesButton)
        self.cancelButton.setText(tr("取消"))
        self.serverTabs.currentItemChanged.connect(lambda _key: self._show())
        self.methodTabs.currentItemChanged.connect(lambda _key: self._show())
        self.serverTabs.setCurrentItem(server if server in ("cn", "global") else "cn")
        self.methodTabs.setCurrentItem(method if method in ("qr", "sms") else "qr")
        QTimer.singleShot(0, self._show)

    def page(self):
        server = self.serverTabs.currentRouteKey() or "cn"
        method = (self.methodTabs.currentRouteKey() or "qr") if server == "cn" else ""
        return self.pages[(server, method)]

    def _show(self):
        server = self.serverTabs.currentRouteKey() or "cn"
        self.methodTabs.setVisible(server == "cn")
        page = self.page()
        self.stack.setCurrentWidget(page)
        if page is self.qrPage:
            self.qrPage.start()
        else:
            self.qrPage.stop()

    # MessageBoxBase calls validate() for the yes button; no page built so far uses it.
    def validate(self):
        return False

    def _confirmed(self, tokens):
        try:
            passport = self.model.finish_sign_in("cn", tokens)
        except Exception as error:  # Saving failed (disk, DPAPI): say so, keep the dialog open.
            self.qrPage.failed(tr("无法保存登录：{error}").format(error=type(error).__name__))
            self.cancelButton.setText(tr("关闭"))
            return
        self.signedIn.emit(passport)
        self.accept()

    def reject(self):
        self.qrPage.stop()
        self.qrPage.done_ = True
        super().reject()
