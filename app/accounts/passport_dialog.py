"""Sign in to Miyoushe by scanning a QR code with the Miyoushe app (PLAN.md, M5 step 1).

The QR code is made and checked off the GUI thread; an expired code is replaced up to MAX_REFRESH times.
Once the phone confirms, PassportModel saves the sign-in and fetches the profile and roles.
"""
import io

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QLabel
from qfluentwidgets import BodyLabel, CaptionLabel, MessageBoxBase, SubtitleLabel

from app.pages.common import secondary, style_primary
from module.hoyo import client
from module.localization import tr

QR_SIZE = 220
POLL_MS = 2000
MAX_REFRESH = 3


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
        except Exception as caught:
            result, error = None, caught
        try:
            self.signals.done.emit(result, error)
        except RuntimeError:
            pass


class PassportSignInDialog(MessageBoxBase):
    signedIn = Signal(object)   # The saved Passport

    def __init__(self, model, parent, *, send=client.default_send):
        super().__init__(parent)
        self.model, self._send = model, send
        self.device = model.store.device()
        self.qr = None
        self.refreshes = 0
        self.polling = False
        self.finished_ = False
        self._calls = set()
        self.titleLabel = SubtitleLabel(tr("登录米游社"), self.widget)
        self.textLabel = secondary(BodyLabel(tr("用米游社 App 扫描二维码，并在手机上确认登录。登录后会显示你的米游社头像和"
                                                "昵称，并按 UID 认出你在《崩坏：因缘精灵》的账号。"), self.widget))
        self.textLabel.setWordWrap(True)
        self.qrLabel = QLabel(self.widget)
        self.qrLabel.setFixedSize(QR_SIZE, QR_SIZE)
        self.qrLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qrLabel.setStyleSheet("QLabel { background: white; border-radius: 8px; }")
        self.statusLabel = CaptionLabel(self.widget)
        self.statusLabel.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.statusLabel.setWordWrap(True)
        self.viewLayout.addWidget(self.titleLabel)
        self.viewLayout.addWidget(self.textLabel)
        self.viewLayout.addWidget(self.qrLabel, 0, Qt.AlignmentFlag.AlignHCenter)
        self.viewLayout.addWidget(self.statusLabel)
        self.widget.setMinimumWidth(420)
        self.yesButton.setText(tr("重新获取二维码"))
        style_primary(self.yesButton)
        self.yesButton.hide()
        self.cancelButton.setText(tr("取消"))
        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self._poll)
        QTimer.singleShot(0, self._create)

    # MessageBoxBase calls validate() for the yes button: here it means "get a new QR code".
    def validate(self):
        self.refreshes = 0
        self._create()
        return False

    def _call(self, work, done):
        call = _Call(work)
        call.signals.done.connect(done)
        call.signals.done.connect(lambda *_args, call=call: self._calls.discard(call))
        self._calls.add(call)
        QThreadPool.globalInstance().start(call)

    def _status(self, text, *, error=False):
        self.statusLabel.setText(text)
        self.statusLabel.setStyleSheet("color: #c42b1c;" if error else "")

    @Slot()
    def _create(self):
        self.timer.stop()
        self.yesButton.hide()
        self.qrLabel.clear()
        self._status(tr("正在获取二维码…"))
        device, send = self.device, self._send
        self._call(lambda: client.create_qr(device, send=send), self._created)

    def _created(self, qr, error):
        if error is not None:
            self._status(tr("无法获取二维码：{error}").format(error=error), error=True)
            self.yesButton.show()
            return
        self.qr = qr
        self.qrLabel.setPixmap(qr_pixmap(qr.url))
        self._status(tr("请用米游社 App 扫码"))
        self.timer.start()

    @Slot()
    def _poll(self):
        if self.polling or self.qr is None or self.finished_:
            return
        self.polling = True
        device, qr, send = self.device, self.qr, self._send
        self._call(lambda: client.poll_qr(device, qr, send=send), self._polled)

    def _polled(self, status, error):
        self.polling = False
        if self.finished_:
            return
        if error is not None:
            self.timer.stop()
            self._status(tr("查询扫码状态失败：{error}").format(error=error), error=True)
            self.yesButton.show()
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
                self.yesButton.show()
        elif status.state == "confirmed":
            self.timer.stop()
            self.finished_ = True
            self._status(tr("已确认，正在读取米游社资料…"))
            self.model.finish_sign_in("cn", status.tokens, done=self._signedIn)

    def _signedIn(self, passport, error):
        if passport is None:
            saved = next((p for p in self.model.passports() if p.server == "cn"), None)
            self._status(tr("登录已保存，但读取资料失败：{error}").format(error=error), error=True)
            if saved is not None:
                self.signedIn.emit(saved)
            self.cancelButton.setText(tr("关闭"))
            return
        self.signedIn.emit(passport)
        self.accept()

    def reject(self):
        self.timer.stop()
        self.finished_ = True
        super().reject()
