"""Sign in to Miyoushe or HoYoLAB (PLAN.md, M5 step 1, "Sign-in methods").

One dialog, the server as tabs (米游社 · 国服 / HoYoLAB · 国际服) and, for Miyoushe, the method (扫码 / 短信验证码).
HoYoLAB takes a password or a Google / Apple / Facebook / X account; those open HoYoverse's page in a
WebView2 window of their own (`OAuthFlow`, module.hoyo.oauth). Every method ends in an stoken; the sign-in is
saved as soon as it's confirmed and PassportModel loads the profile and roles in the background. When a
request asks for a captcha, `CaptchaFlow` opens a one-shot page in the user's own browser
(module.hoyo.captcha) and waits for the answer off the GUI thread.

The QR code is made and checked off the GUI thread; an expired code is replaced up to MAX_REFRESH times.
"""
import io
import re

from PySide6.QtCore import QObject, QRegularExpression, QRunnable, QThreadPool, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QPixmap, QRegularExpressionValidator
from PySide6.QtWidgets import QHBoxLayout, QLabel, QStackedWidget, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, CaptionLabel, FluentIcon, LineEdit, MessageBoxBase, PasswordLineEdit,
                            PushButton, SegmentedWidget, StrongBodyLabel, SubtitleLabel)

from app.overview.widgets import LinkButton
from app.pages.common import secondary, style_primary
from module.hoyo import captcha, client, hoyolab, oauth
from module.localization import get_current_language, tr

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


class OAuthFlow(QObject):
    """A Google / Apple / Facebook / X sign-in window (module.hoyo.oauth), run as its own process.
    finished(oauth.Answer) on the GUI thread once it closes, however it closes."""
    finished = Signal(object)
    GUARD_MS = (oauth.WINDOW_TIMEOUT + 60) * 1000   # The window closes itself sooner; this is the backstop

    def __init__(self, parent=None, *, launch=None):
        super().__init__(parent)
        self._launch = launch or oauth.launch
        self._calls = _Calls()
        self.process = None
        self.guard = QTimer(self)
        self.guard.setSingleShot(True)
        self.guard.timeout.connect(lambda: oauth.kill(self.process))

    @property
    def running(self):
        return self.process is not None

    def start(self, provider, language="zh_CN"):
        """False if the window couldn't be started (then nothing more is emitted)."""
        if self.process is not None:
            return False
        try:
            process = self._launch(provider, language)
        except (OSError, KeyError, ValueError):
            return False
        self.process = process
        self.guard.start(self.GUARD_MS)

        def done(answer, error):
            try:
                if self.process is process:
                    self.process = None
                    self.guard.stop()
                self.finished.emit(answer if error is None else oauth.Answer(error="unreadable"))
            except RuntimeError:  # The dialog is gone already
                pass
        self._calls.run(lambda: oauth.read_answer(process, provider), done)
        return True

    def cancel(self):
        oauth.close(self.process)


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


class SmsPage(QWidget):
    """Sign in with a code Miyoushe texts to a mainland China number. Nothing typed here is kept: the number
    and the code are used for the two requests and go when the dialog closes."""
    confirmed = Signal(object)
    changed = Signal()          # Whether the dialog's 登录 button can be pressed

    def __init__(self, model, parent=None, *, send=client.default_send, open_url=None):
        super().__init__(parent)
        self.model, self._send = model, send
        self.device = model.store.device()
        self.action_type = ""
        self.busy = False
        self.left = 0
        self._calls = _Calls()
        self.captcha = CaptchaFlow(self, open_url=open_url)
        self.captcha.finished.connect(self._captchaDone)
        self._afterCaptcha = None
        self.textLabel = secondary(BodyLabel(tr("用绑定米游社的中国大陆手机号接收验证码登录。"), self))
        self.textLabel.setWordWrap(True)
        self.areaLabel = StrongBodyLabel("+86", self)
        self.phoneEdit = LineEdit(self)
        self.phoneEdit.setPlaceholderText(tr("手机号"))
        self.phoneEdit.setMaxLength(11)
        self.phoneEdit.setValidator(QRegularExpressionValidator(QRegularExpression(r"\d{0,11}"), self))
        self.phoneEdit.textChanged.connect(lambda _text: self._refresh())
        self.sendButton = PushButton(self)
        self.sendButton.clicked.connect(self.sendCode)
        phone = QHBoxLayout()
        phone.setSpacing(8)
        phone.addWidget(self.areaLabel)
        phone.addWidget(self.phoneEdit, 1)
        phone.addWidget(self.sendButton)
        self.codeEdit = LineEdit(self)
        self.codeEdit.setPlaceholderText(tr("短信验证码"))
        self.codeEdit.setMaxLength(6)
        self.codeEdit.setValidator(QRegularExpressionValidator(QRegularExpression(r"\d{0,6}"), self))
        self.codeEdit.textChanged.connect(lambda _text: self._refresh())
        self.codeEdit.returnPressed.connect(self.primary)
        self.statusLabel = CaptionLabel(self)
        self.statusLabel.setWordWrap(True)
        self.reopenButton = LinkButton(tr("重新打开验证页面"), self, size=12)
        self.reopenButton.clicked.connect(self.captcha.reopen)
        self.reopenButton.hide()
        status = QHBoxLayout()
        status.setSpacing(8)
        status.addWidget(self.statusLabel, 1)
        status.addWidget(self.reopenButton)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self.textLabel)
        layout.addLayout(phone)
        layout.addWidget(self.codeEdit)
        layout.addLayout(status)
        layout.addStretch(1)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._tick)
        self._refresh()

    primaryText = property(lambda self: tr("登录"))

    def phone(self):
        return self.phoneEdit.text().strip()

    def phone_ok(self):
        return re.fullmatch(client.MOBILE, self.phone()) is not None

    def canSubmit(self):
        return (not self.busy and bool(self.action_type) and self.phone_ok()
                and re.fullmatch(r"\d{6}", self.codeEdit.text().strip()) is not None)

    def _refresh(self):
        self.sendButton.setText(tr("重新发送（{seconds} 秒）").format(seconds=self.left) if self.left
                                else tr("获取验证码") if not self.action_type else tr("重新发送"))
        self.sendButton.setEnabled(not self.busy and not self.left and self.phone_ok())
        self.phoneEdit.setEnabled(not self.busy)
        self.changed.emit()

    def _status(self, text, *, error=False):
        self.statusLabel.setText(text)
        self.statusLabel.setStyleSheet(f"color: {ERROR_COLOR};" if error else "")

    def _tick(self):
        self.left = max(0, self.left - 1)
        if not self.left:
            self.timer.stop()
        self._refresh()

    def _working(self, on):
        self.busy = on
        self._refresh()

    # Captchas: open the page in the browser, then do the step again with the answer.
    def _needsCaptcha(self, error, again):
        if not self.captcha.start(error.aigis):
            self._status(tr("需要人机验证，但没能读取验证信息，请稍后重试"), error=True)
            self._working(False)
            return
        self._afterCaptcha = again
        self.reopenButton.show()
        self._status(tr("已在浏览器中打开人机验证，完成后会自动继续"))

    def _captchaDone(self, header):
        self.reopenButton.hide()
        again, self._afterCaptcha = self._afterCaptcha, None
        if header and again is not None:
            again(header)
        else:
            self._status(tr("人机验证没有完成，可以重试"), error=True)
            self._working(False)

    def sendCode(self, aigis=""):
        if not self.phone_ok():
            self._status(tr("请输入 11 位手机号"), error=True)
            return
        self._working(True)
        self._status(tr("正在发送验证码…"))
        device, send, mobile = self.device, self._send, self.phone()
        self._calls.run(lambda: client.send_sms_code(device, mobile, aigis=aigis or "", send=send), self._sent)

    def _sent(self, sent, error):
        if isinstance(error, client.CaptchaRequired):
            self._needsCaptcha(error, self.sendCode)
            return
        self._working(False)
        if error is not None:
            self._status(str(error), error=True)
            return
        self.action_type = sent.action_type
        self.left = sent.countdown
        self.timer.start()
        self._status(tr("验证码已发送，请查看短信"))
        self.codeEdit.setFocus()
        self._refresh()

    def primary(self, aigis=""):
        if not self.canSubmit():
            if not self.action_type:
                self._status(tr("请先获取验证码"), error=True)
            return
        self._working(True)
        self._status(tr("正在登录…"))
        device, send, mobile, code = self.device, self._send, self.phone(), self.codeEdit.text().strip()
        action = self.action_type
        self._calls.run(lambda: client.sign_in_with_sms(device, mobile, code, action, aigis=aigis or "", send=send),
                        self._signedIn)

    def _signedIn(self, tokens, error):
        if isinstance(error, client.CaptchaRequired):
            self._needsCaptcha(error, self.primary)
            return
        self._working(False)
        if error is not None:
            self._status(str(error), error=True)
            return
        self._status(tr("已登录，正在读取米游社资料…"))
        self.confirmed.emit(tokens)

    def failed(self, text):
        self._status(text, error=True)

    def stop(self):
        self.captcha.cancel()
        self.timer.stop()


class HoyolabPage(QWidget):
    """Sign in to HoYoLAB with a HoYoverse account (email or username) and password, or with a Google /
    Apple / Facebook / X account through HoYoverse's page in its own window. If HoYoverse doesn't know this
    device, it emails a code first: the page switches to that step. Neither the password nor the
    provider's token is kept."""
    confirmed = Signal(object)
    changed = Signal()

    ACCOUNT_PAGE = "https://account.hoyoverse.com/"

    def __init__(self, model, parent=None, *, send=client.default_send, open_url=None, launch_oauth=None,
                 oauth_missing=None):
        super().__init__(parent)
        self.model, self._send = model, send
        self._open = open_url or (lambda url: QDesktopServices.openUrl(QUrl(url)))
        self.device = model.store.device()
        self.busy = False
        self.check = None           # hoyolab.EmailCheck while the email step is showing
        self.verify = ""            # The verified x-rpc-verify value, for the second sign-in
        self.thirdParty = None      # (thirdparty_type, token) while signing in with Google / Apple / …
        self.oauth = OAuthFlow(self, launch=launch_oauth)
        self.oauth.finished.connect(self._oauthDone)
        self._provider = ""
        self._calls = _Calls()
        self.captcha = CaptchaFlow(self, open_url=open_url)
        self.captcha.finished.connect(self._captchaDone)
        self._afterCaptcha = None
        self.textLabel = secondary(BodyLabel(tr("用 HoYoverse 账号（邮箱或用户名）和密码登录。密码只用于这一次登录，不会保存。"), self))
        self.textLabel.setWordWrap(True)
        self.accountEdit = LineEdit(self)
        self.accountEdit.setPlaceholderText(tr("邮箱或用户名"))
        self.accountEdit.textChanged.connect(lambda _text: self.changed.emit())
        self.passwordEdit = PasswordLineEdit(self)
        self.passwordEdit.setPlaceholderText(tr("密码"))
        self.passwordEdit.textChanged.connect(lambda _text: self.changed.emit())
        self.passwordEdit.returnPressed.connect(self.primary)
        # Google / Apple / Facebook / X, or why not and the way round it.
        missing = oauth.available() if oauth_missing is None else oauth_missing
        self.providerLabel = secondary(CaptionLabel(tr("或使用以下账号登录："), self))
        self.providerButtons = {}
        providers = QHBoxLayout()
        providers.setSpacing(6)
        providers.addWidget(self.providerLabel)
        for key, provider in oauth.PROVIDERS.items():
            button = PushButton(provider.name, self)
            button.clicked.connect(lambda _checked=False, key=key: self.startThirdParty(key))
            self.providerButtons[key] = button
            providers.addWidget(button)
        providers.addStretch(1)
        self.thirdPartyLabel = secondary(CaptionLabel(
            tr("这台电脑缺少 Microsoft Edge WebView2 运行时，暂时不能用 Google、Apple 等账号登录。可以先在 HoYoverse 账号中心设置密码，再用密码登录。")
            if missing == "runtime" else
            tr("当前版本不能用 Google、Apple 等账号登录。可以先在 HoYoverse 账号中心设置密码，再用密码登录。"), self))
        self.thirdPartyLabel.setWordWrap(True)
        self.accountButton = LinkButton(tr("打开账号中心"), self, size=12)
        self.accountButton.clicked.connect(lambda: self._open(self.ACCOUNT_PAGE))
        third = QHBoxLayout()
        third.setSpacing(6)
        third.addWidget(self.thirdPartyLabel, 1)
        third.addWidget(self.accountButton)
        self.providersShown = not missing
        for widget in (self.providerLabel, *self.providerButtons.values()):
            widget.setVisible(self.providersShown)
        self.thirdPartyLabel.setVisible(not self.providersShown)
        self.accountButton.setVisible(not self.providersShown)
        self.passwordStep = QWidget(self)
        step = QVBoxLayout(self.passwordStep)
        step.setContentsMargins(0, 0, 0, 0)
        step.setSpacing(10)
        step.addWidget(self.textLabel)
        step.addWidget(self.accountEdit)
        step.addWidget(self.passwordEdit)
        step.addLayout(providers)
        step.addLayout(third)
        # The email step.
        self.emailStep = QWidget(self)
        self.emailLabel = BodyLabel(self.emailStep)
        self.emailLabel.setWordWrap(True)
        self.codeEdit = LineEdit(self.emailStep)
        self.codeEdit.setPlaceholderText(tr("邮箱验证码"))
        self.codeEdit.setMaxLength(8)
        self.codeEdit.textChanged.connect(lambda _text: self.changed.emit())
        self.codeEdit.returnPressed.connect(self.primary)
        self.sendButton = PushButton(tr("重新发送"), self.emailStep)
        self.sendButton.clicked.connect(lambda: self.sendCode())
        self.backButton = LinkButton(tr("返回"), self.emailStep, size=12)
        self.backButton.clicked.connect(self.back)
        code = QHBoxLayout()
        code.setSpacing(8)
        code.addWidget(self.codeEdit, 1)
        code.addWidget(self.sendButton)
        email = QVBoxLayout(self.emailStep)
        email.setContentsMargins(0, 0, 0, 0)
        email.setSpacing(10)
        email.addWidget(self.emailLabel)
        email.addLayout(code)
        email.addWidget(self.backButton, 0, Qt.AlignmentFlag.AlignLeft)
        self.emailStep.hide()
        self.statusLabel = CaptionLabel(self)
        self.statusLabel.setWordWrap(True)
        self.reopenButton = LinkButton(tr("重新打开验证页面"), self, size=12)
        self.reopenButton.clicked.connect(self.captcha.reopen)
        self.reopenButton.hide()
        status = QHBoxLayout()
        status.setSpacing(8)
        status.addWidget(self.statusLabel, 1)
        status.addWidget(self.reopenButton)
        self.noteLabel = secondary(CaptionLabel(tr("国际服的角色要等《崩坏：因缘精灵》国际服上线后才会出现，在那之前只显示头像和昵称。"), self))
        self.noteLabel.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self.passwordStep)
        layout.addWidget(self.emailStep)
        layout.addLayout(status)
        layout.addStretch(1)
        layout.addWidget(self.noteLabel)

    primaryText = property(lambda self: tr("验证并登录") if self.check is not None else tr("登录"))

    def canSubmit(self):
        if self.busy:
            return False
        if self.check is not None:
            return bool(self.codeEdit.text().strip())
        return bool(self.accountEdit.text().strip() and self.passwordEdit.text())

    def _status(self, text, *, error=False):
        self.statusLabel.setText(text)
        self.statusLabel.setStyleSheet(f"color: {ERROR_COLOR};" if error else "")

    def _working(self, on):
        self.busy = on
        for widget in (self.accountEdit, self.passwordEdit, self.codeEdit, self.sendButton,
                       *self.providerButtons.values()):
            widget.setEnabled(not on)
        self.changed.emit()

    def _needsCaptcha(self, error, again):
        if not self.captcha.start(error.aigis, oversea=True):
            self._status(tr("需要人机验证，但没能读取验证信息，请稍后重试"), error=True)
            self._working(False)
            return
        self._afterCaptcha = again
        self.reopenButton.show()
        self._status(tr("已在浏览器中打开人机验证，完成后会自动继续"))

    def _captchaDone(self, header):
        self.reopenButton.hide()
        again, self._afterCaptcha = self._afterCaptcha, None
        if header and again is not None:
            again(header)
        else:
            self._status(tr("人机验证没有完成，可以重试"), error=True)
            self._working(False)

    # The password step.
    def primary(self, aigis=""):
        if self.check is not None:
            self.verifyCode()
            return
        if not self.canSubmit():
            return
        self._signIn(aigis or "")

    def _signIn(self, aigis=""):
        self._working(True)
        self._status(tr("正在登录…"))
        device, send, verify = self.device, self._send, self.verify
        if self.thirdParty is not None:
            code, token = self.thirdParty
            self._calls.run(lambda: hoyolab.sign_in_with_third_party(device, code, token, aigis=aigis,
                                                                     verify=verify, send=send), self._signedIn)
            return
        account, password = self.accountEdit.text().strip(), self.passwordEdit.text()
        self._calls.run(lambda: hoyolab.sign_in_with_password(device, account, password, aigis=aigis,
                                                              verify=verify, send=send), self._signedIn)

    def _signedIn(self, tokens, error):
        if isinstance(error, client.CaptchaRequired):
            self._needsCaptcha(error, self._signIn)
            return
        if isinstance(error, client.VerificationRequired):
            self._startEmail(error.risk)
            return
        self._working(False)
        if error is not None:
            self.verify, self.thirdParty = "", None
            self._status(str(error), error=True)
            return
        self.thirdParty = None
        self.passwordEdit.clear()  # Not needed any more; nothing keeps it.
        self._status(tr("已登录，正在读取 HoYoLAB 资料…"))
        self.confirmed.emit(tokens)

    # Google / Apple / Facebook / X.
    def startThirdParty(self, provider):
        if self.busy or not self.providersShown or provider not in oauth.PROVIDERS:
            return
        self._provider = oauth.PROVIDERS[provider].name
        self._working(True)
        if not self.oauth.start(provider, get_current_language()):
            self._working(False)
            self._status(tr("无法打开 {name} 登录窗口，请稍后重试").format(name=self._provider), error=True)
            return
        self._status(tr("已打开 {name} 登录窗口，请在窗口中完成登录…").format(name=self._provider))

    def _oauthDone(self, answer):
        if answer.token:
            self.thirdParty, self.verify = (answer.code, answer.token), ""
            self._signIn()
            return
        self._working(False)
        if answer.error == "timeout":
            self._status(tr("登录窗口长时间没有完成，已自动关闭，可以重试"), error=True)
        elif answer.error == "runtime":
            self._status(tr("无法打开登录窗口：Microsoft Edge WebView2 运行时缺失或无法启动。可以改用密码登录。"), error=True)
        elif answer.error:
            self._status(tr("登录窗口没有返回登录结果，可以重试"), error=True)
        else:
            self._status(tr("已关闭 {name} 登录窗口").format(name=self._provider))

    # The email step.
    def _startEmail(self, risk):
        self._status(tr("正在读取邮箱验证…"))
        device, send = self.device, self._send
        self._calls.run(lambda: hoyolab.email_check(device, risk, send=send), self._emailShown)

    def _emailShown(self, check, error):
        self._working(False)
        if error is not None:
            self._status(str(error), error=True)
            return
        self.check = check
        self.passwordStep.hide()
        self.emailStep.show()
        self.emailLabel.setText(tr("HoYoverse 需要确认是你本人在新设备上登录。验证码会发到 {email}。").format(
            email=check.email or tr("账号绑定的邮箱")))
        self.changed.emit()
        if check.sent:
            self._status(tr("验证码已发送，请查看邮箱"))
        else:
            self.sendCode()

    def sendCode(self, aigis=""):
        if self.check is None:
            return
        self._working(True)
        self._status(tr("正在发送邮箱验证码…"))
        device, send, check = self.device, self._send, self.check
        self._calls.run(lambda: hoyolab.send_email_code(device, check, aigis=aigis or "", send=send), self._codeSent)

    def _codeSent(self, _result, error):
        if isinstance(error, client.CaptchaRequired):
            self._needsCaptcha(error, self.sendCode)
            return
        self._working(False)
        if error is not None:
            self._status(str(error), error=True)
            return
        self._status(tr("验证码已发送，请查看邮箱"))
        self.codeEdit.setFocus()

    def verifyCode(self):
        if not self.canSubmit():
            return
        self._working(True)
        self._status(tr("正在验证…"))
        device, send, check, code = self.device, self._send, self.check, self.codeEdit.text().strip()
        self._calls.run(lambda: hoyolab.verify_email_code(device, check, code, send=send), self._verified)

    def _verified(self, verify, error):
        if error is not None:
            self._working(False)
            self._status(str(error), error=True)
            return
        self.verify = verify
        self._signIn()

    def back(self):
        self.check, self.verify, self.thirdParty = None, "", None
        self.codeEdit.clear()
        self.emailStep.hide()
        self.passwordStep.show()
        self._status("")
        self.changed.emit()

    def failed(self, text):
        self._status(text, error=True)

    def stop(self):
        self.captcha.cancel()
        self.oauth.cancel()


class PassportSignInDialog(MessageBoxBase):
    signedIn = Signal(object)   # The saved Passport

    def __init__(self, model, parent, *, send=client.default_send, server="cn", method="qr", open_url=None,
                 launch_oauth=None, oauth_missing=None):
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
        self.qrPage.confirmed.connect(lambda tokens: self._confirmed(tokens, self.qrPage))
        self.smsPage = SmsPage(model, self.stack, send=send, open_url=open_url)
        self.smsPage.confirmed.connect(lambda tokens: self._confirmed(tokens, self.smsPage))
        self.smsPage.changed.connect(self._buttons)
        self.hoyolabPage = HoyolabPage(model, self.stack, send=send, open_url=open_url, launch_oauth=launch_oauth,
                                       oauth_missing=oauth_missing)
        self.hoyolabPage.confirmed.connect(lambda tokens: self._confirmed(tokens, self.hoyolabPage, "global"))
        self.hoyolabPage.changed.connect(self._buttons)
        self.pages = {("cn", "qr"): self.qrPage, ("cn", "sms"): self.smsPage, ("global", ""): self.hoyolabPage}
        for page in (self.qrPage, self.smsPage, self.hoyolabPage):
            self.stack.addWidget(page)
        self.viewLayout.addWidget(self.titleLabel)
        self.viewLayout.addWidget(self.introLabel)
        self.viewLayout.addLayout(tabs)
        self.viewLayout.addWidget(self.stack)
        self.widget.setMinimumWidth(480)
        style_primary(self.yesButton)
        self.cancelButton.setText(tr("取消"))
        # Pick the starting tab before listening, so no other page starts (the QR page would ask for a code).
        self.serverTabs.setCurrentItem(server if server in ("cn", "global") else "cn")
        self.methodTabs.setCurrentItem(method if method in ("qr", "sms") else "qr")
        self.serverTabs.currentItemChanged.connect(lambda _key: self._show())
        self.methodTabs.currentItemChanged.connect(lambda _key: self._show())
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
        self._buttons()

    def _buttons(self):
        """The dialog's own button is the page's 登录 (pages that have one); QR signs in by itself."""
        page = self.page()
        has = hasattr(page, "primary")
        self.yesButton.setVisible(has)
        if has:
            self.yesButton.setText(page.primaryText)
            self.yesButton.setEnabled(page.canSubmit())

    # MessageBoxBase calls validate() for the yes button: the page signs in, the dialog stays open meanwhile.
    def validate(self):
        page = self.page()
        if hasattr(page, "primary"):
            page.primary()
        return False

    def _confirmed(self, tokens, page, server="cn"):
        try:
            passport = self.model.finish_sign_in(server, tokens)
        except Exception as error:  # Saving failed (disk, DPAPI): say so, keep the dialog open.
            page.failed(tr("无法保存登录：{error}").format(error=type(error).__name__))
            self.cancelButton.setText(tr("关闭"))
            return
        self.signedIn.emit(passport)
        self.accept()

    def reject(self):
        self.qrPage.stop()
        self.qrPage.done_ = True
        self.smsPage.stop()
        self.hoyolabPage.stop()
        self.hoyolabPage.passwordEdit.clear()
        super().reject()
