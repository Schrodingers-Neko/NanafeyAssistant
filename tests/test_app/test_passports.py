"""Miyoushe sign-in UI (PLAN.md, M5 step 1): the QR dialog, the Accounts page card and avatar linking.

Everything talks to a fake Miyoushe; nothing here reaches the network or the real userdata.
"""
import pytest
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QWidget

from app.accounts import avatar, passport_dialog
from app.accounts.passport_card import PassportSection as PassportCard
from app.accounts.passport_dialog import PassportSignInDialog
from app.content.passport_model import PassportModel
from module.hoyo import client, store
from module.hoyo.client import Role, Tokens

TOKENS = Tokens("10001", "mid1", "v2_stoken", "ctoken", "ltoken")
ROLE = Role("abc_cn", "prod_cb301_cn", "123456789", "因缘师", 38, "幸福测试1服")


class Server:
    """Answers by URL (a list answers in turn, its last answer repeating); records the URLs asked."""

    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def __call__(self, method, url, headers, params=None, body=None):
        self.asked.append(url)
        answer = self.answers[url]
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        return 200, answer, {}


def ok(data):
    return {"retcode": 0, "message": "OK", "data": data}


SIGNED_IN = {
    client.COOKIE_TOKEN_BY_STOKEN: ok({"uid": "10001", "cookie_token": "ctoken"}),
    client.LTOKEN_BY_STOKEN: ok({"ltoken": "ltoken"}),
    client.USER_FULL_INFO: ok({"user_info": {"uid": "10001", "nickname": "测试昵称", "avatar_url": "https://a/1.png"}}),
    client.GAME_ROLES: ok({"list": [{"game_biz": "abc_cn", "region": "prod_cb301_cn", "game_uid": "123456789",
                                     "nickname": "因缘师", "level": 38, "region_name": "幸福测试1服"}]}),
}


@pytest.fixture
def passports(tmp_path):
    return store.PassportStore(tmp_path, protect=lambda data: b"sealed:" + data[::-1],
                               unprotect=lambda data: data[len(b"sealed:"):][::-1])


@pytest.fixture
def parent(qtbot):
    widget = QWidget()
    widget.resize(900, 700)
    qtbot.addWidget(widget)
    return widget


def test_scanning_the_qr_code_saves_the_sign_in_and_links_the_game_account(qtbot, passports, parent, monkeypatch):
    monkeypatch.setattr(passport_dialog, "POLL_MS", 20)
    server = Server({
        client.APP_QR_CREATE: ok({"url": "https://user.mihoyo.com/qr?ticket=t1", "ticket": "t1"}),
        client.APP_QR_QUERY: [ok({"status": "Created"}), ok({"status": "Scanned"}),
                              ok({"status": "Confirmed", "user_info": {"aid": "10001", "mid": "mid1"},
                                  "tokens": [{"token_type": 1, "token": "v2_stoken"}]})],
        **SIGNED_IN,
    })
    model = PassportModel(store=passports, send=server)
    dialog = PassportSignInDialog(model, parent, send=server)
    signed = []
    dialog.signedIn.connect(signed.append)
    qtbot.waitUntil(lambda: not dialog.qrPage.qrLabel.pixmap().isNull(), timeout=3000)
    qtbot.waitUntil(lambda: bool(signed), timeout=5000)
    # The dialog is done once the sign-in is saved; the profile and roles load afterwards.
    assert signed[0].id == "cn_10001" and not signed[0].nickname
    qtbot.waitUntil(lambda: not model.busy, timeout=5000)
    [saved] = model.passports()
    assert saved.nickname == "测试昵称"
    assert model.game_roles(saved) == (ROLE,)
    assert model.for_account("123456789", "cn") == saved and model.for_account("987654321", "cn") is None
    assert model.for_account("123456789", "global") is None
    assert passports.tokens(saved.id) == TOKENS
    assert "v2_stoken" not in (passports.root / "passports.yaml").read_text(encoding="utf-8")


def test_an_expired_code_is_replaced_then_the_user_is_asked(qtbot, passports, parent, monkeypatch):
    monkeypatch.setattr(passport_dialog, "POLL_MS", 10)
    server = Server({
        client.APP_QR_CREATE: ok({"url": "https://user.mihoyo.com/qr?ticket=t1", "ticket": "t1"}),
        client.APP_QR_QUERY: {"retcode": -3501, "message": "expired"},
    })
    dialog = PassportSignInDialog(PassportModel(store=passports, send=server), parent, send=server)
    qtbot.waitUntil(lambda: not dialog.qrPage.retryButton.isHidden(), timeout=5000)
    assert server.asked.count(client.APP_QR_CREATE) == 1 + passport_dialog.MAX_REFRESH
    assert dialog.qrPage.statusLabel.text() == "二维码已过期"
    dialog.reject()


def test_a_hidden_qr_page_makes_no_new_code(qtbot, passports, parent, monkeypatch):
    """A status check under way when the user switches to SMS answers 'expired': no new code, no polling."""
    monkeypatch.setattr(passport_dialog, "POLL_MS", 20)
    server = Server({client.APP_QR_CREATE: ok({"url": "https://user.mihoyo.com/qr?ticket=t1", "ticket": "t1"}),
                     client.APP_QR_QUERY: {"retcode": -3501, "message": "expired"}})
    page = passport_dialog.QrPage(PassportModel(store=passports, send=server), parent, send=server)
    page.start()
    qtbot.waitUntil(lambda: page.qr is not None and not page.polling, timeout=3000)
    page.timer.stop()
    created = server.asked.count(client.APP_QR_CREATE)
    refreshes = page.refreshes
    page._poll()  # A check under way…
    page.stop()   # …when the user switches tabs (its answer arrives only after this).
    qtbot.waitUntil(lambda: not page.polling, timeout=3000)
    qtbot.wait(100)
    assert server.asked.count(client.APP_QR_CREATE) == created and page.qr is None
    assert not page.timer.isActive() and page.refreshes == refreshes
    page.start()  # Back on the tab: a fresh code.
    qtbot.waitUntil(lambda: server.asked.count(client.APP_QR_CREATE) == created + 1, timeout=3000)
    qtbot.waitUntil(lambda: page.qr is not None and not page.creating, timeout=3000)  # Its answer is in: none
    page.stop()                                                                    # arrives after the test
    qtbot.waitUntil(lambda: not page.polling, timeout=3000)


def test_a_failed_qr_request_says_so_and_offers_a_retry(qtbot, passports, parent):
    server = Server({client.APP_QR_CREATE: {"retcode": -1, "message": "系统繁忙"}})
    dialog = PassportSignInDialog(PassportModel(store=passports, send=server), parent, send=server)
    qtbot.waitUntil(lambda: not dialog.qrPage.retryButton.isHidden(), timeout=3000)
    assert dialog.qrPage.statusLabel.text().startswith("无法获取二维码")
    asked = server.asked.count(client.APP_QR_CREATE)
    dialog.qrPage.retryButton.click()  # Asks for a new code.
    qtbot.waitUntil(lambda: server.asked.count(client.APP_QR_CREATE) == asked + 1, timeout=3000)
    assert not dialog.validate()  # The dialog's own button does nothing on this page.
    dialog.reject()


def test_the_card_lists_sign_ins_with_their_role_and_signs_out(qtbot, passports):
    passports.save("cn", TOKENS, client.Profile("10001", "测试昵称", ""), [ROLE])
    model = PassportModel(store=passports)
    card = PassportCard(model)
    qtbot.addWidget(card)
    [row] = card.rows
    assert row.nameLabel.text() == "测试昵称"
    assert "幸福测试1服" in row.lineLabel.text() and "Lv.38" in row.lineLabel.text()
    assert "123456789" not in row.lineLabel.text()
    assert card.hintLabel.isHidden()  # The "why sign in" hint shows only when nobody is signed in.
    model.sign_out("cn_10001")
    assert card.rows == [] and not card.hintLabel.isHidden()
    assert passports.tokens("cn_10001") is None


def test_a_sign_in_miyoushe_no_longer_accepts_is_marked_expired(qtbot, passports):
    passports.save("cn", TOKENS, client.Profile("10001", "测试昵称", ""), [ROLE])
    refused = {"retcode": -100, "message": "登录失效"}
    server = Server({client.USER_FULL_INFO: refused,  # The saved cookies first: refused…
                     client.COOKIE_TOKEN_BY_STOKEN: refused, client.LTOKEN_BY_STOKEN: refused,
                     client.WEB_QR_CREATE: refused})  # …then the stoken itself.
    model = PassportModel(store=passports, send=server)
    card = PassportCard(model)
    qtbot.addWidget(card)
    signed_out = []
    model.signedOut.connect(signed_out.append)
    with qtbot.waitSignal(model.failed, timeout=3000) as failed:
        model.refresh("cn_10001")
    assert failed.args == ["expired"] and [p.id for p in signed_out] == ["cn_10001"]
    assert model.passports()[0].status == "expired"
    row = card.rows[0]
    assert row.lineLabel.text() == "登录已失效，请重新登录"
    assert row.refreshButton.isHidden() and not row.signInButton.isHidden()
    asked = []
    card.signInAgainClicked.connect(asked.append)
    row.signInButton.click()
    qtbot.waitUntil(lambda: asked == ["cn"], timeout=2000)  # Delivered after the click returns
    model._refreshStale()  # An expired sign-in isn't tried again (and not announced again).
    assert not model.busy and len(signed_out) == 1


def test_linked_accounts_paint_the_miyoushe_avatar(qtbot, passports, monkeypatch):
    passports.save("cn", TOKENS, client.Profile("10001", "测试昵称", "https://a/1.png"), [ROLE])
    model = PassportModel(store=passports)
    photo = QPixmap(8, 8)
    photo.fill(QColor("red"))
    model._pixmaps["cn_10001"] = photo
    monkeypatch.setattr(avatar, "_link_source", None)

    def link(uid, server, setting=""):
        passport = model.linked(uid, server, setting)
        role = model.role_for(passport, uid)
        return avatar.Linked(passport.id, passport.nickname, model.avatar(passport), role.level) if passport else None

    avatar.set_link_source(link)
    assert avatar.photo_for("123456789", "cn") is photo and avatar.linked("123456789").level == 38
    assert avatar.photo_for("987654321", "cn") is None and avatar.photo_for("", "cn") is None
    assert model.linked("123456789", "cn", "none") is None  # Linking turned off for this account.
    assert model.linked("555", "cn", "cn_10001").id == "cn_10001"  # Pinned by hand, whatever the UID.
    assert [r.game_uid for _p, r in model.unclaimed([])] == ["123456789"]
    assert model.unclaimed(["123456789"]) == ()
    image = QPixmap(40, 40)
    image.fill(QColor("white"))
    from PySide6.QtGui import QPainter
    painter = QPainter(image)
    avatar.paint_avatar(painter, image.rect(), 0, "测试昵称", pixmap=photo)
    painter.end()
    assert image.toImage().pixelColor(20, 20) == QColor("red")
    assert image.toImage().pixelColor(1, 1) == QColor("white")  # Clipped to a circle.


def test_the_miyoushe_avatar_frame_is_loaded_and_drawn_around_the_photo(qtbot, passports, parent, tmp_path,
                                                                       monkeypatch):
    import os
    from PySide6.QtGui import QPainter
    from app.content import passport_model
    from module.hna import content
    folder = tmp_path / "avatars"
    folder.mkdir()
    monkeypatch.setattr(passport_model, "avatar_folder", lambda: str(folder))
    monkeypatch.setattr(passport_model, "network_enabled", lambda: False)
    frame_url = "https://a/frame.png"
    frame = QPixmap(16, 16)
    frame.fill(QColor("blue"))
    cached = content.image_path(frame_url, str(folder))
    os.makedirs(os.path.dirname(cached), exist_ok=True)
    assert frame.save(cached, "PNG")
    passports.save("cn", TOKENS, client.Profile("10001", "测试昵称", "https://a/1.png", frame_url), [ROLE])
    model = PassportModel(store=passports)
    passport = model.passports()[0]
    assert model.pendant(passport) is not None and model.avatar(passport) is None  # The photo isn't cached.
    card = PassportCard(model, parent)
    assert card.rows[0].avatar.width() == 52  # Room for the frame around the 40 px photo.

    photo = QPixmap(8, 8)
    photo.fill(QColor("red"))
    image = QPixmap(40, 40)
    image.fill(QColor("white"))
    painter = QPainter(image)
    avatar.paint_avatar(painter, image.rect(), 0, "测试昵称", pixmap=photo, pendant=model.pendant(passport))
    painter.end()
    pixels = image.toImage()
    assert pixels.pixelColor(2, 20) == QColor("blue")  # The frame, outside the photo
    assert pixels.pixelColor(20, 20) == QColor("blue")  # An opaque test frame covers the photo too.
    image.fill(QColor("white"))
    painter = QPainter(image)
    avatar.paint_avatar(painter, image.rect(), 0, "测试昵称", pixmap=photo)
    painter.end()
    assert image.toImage().pixelColor(2, 20) == QColor("red")  # Without a frame the photo fills the circle.


def test_signing_out_shows_the_accounts_own_avatar(qtbot, parent):
    from app.accounts.dialogs import SignOutPassportDialog
    photo = QPixmap(8, 8)
    photo.fill(QColor("red"))
    dialog = SignOutPassportDialog("测试昵称", parent, photo)
    assert dialog.mascotLabel is None and dialog.avatar._pixmap is photo
    assert dialog.avatar.parent() is dialog.widget
    dialog.reject()


def test_a_network_failure_is_retried_once_before_the_user_is_told(qtbot, passports, monkeypatch):
    from app.content import passport_model
    monkeypatch.setattr(passport_model, "RETRY_AFTER_MS", 20)
    passports.save("cn", Tokens("10001", "mid1", "v2_stoken"))
    calls = []

    def flaky(method, url, headers, params=None, body=None):
        calls.append(url)
        if url == client.USER_FULL_INFO and calls.count(url) == 1:
            raise TimeoutError("connect timeout")
        return Server(dict(SIGNED_IN))(method, url, headers, params, body)

    model = PassportModel(store=passports, send=flaky)
    card = PassportCard(model)
    qtbot.addWidget(card)
    told = []
    model.failed.connect(told.append)
    model.refresh("cn_10001")
    assert "正在加载米游社资料" in card.rows[0].lineLabel.text()
    qtbot.waitUntil(lambda: bool(model.passports()[0].nickname), timeout=5000)
    assert calls.count(client.USER_FULL_INFO) == 2 and told == [] and not model.busy


def test_a_network_failure_twice_is_reported_and_left_to_retry(qtbot, passports, monkeypatch):
    from app.content import passport_model
    monkeypatch.setattr(passport_model, "RETRY_AFTER_MS", 20)
    passports.save("cn", Tokens("10001", "mid1", "v2_stoken"))

    def down(*_args):
        raise TimeoutError("connect timeout")

    model = PassportModel(store=passports, send=down)
    card = PassportCard(model)
    qtbot.addWidget(card)
    with qtbot.waitSignal(model.failed, timeout=5000) as failed:
        model.refresh("cn_10001")
    assert "网络错误" in failed.args[0] and not model.busy
    assert card.rows[0].nameLabel.text() == "米游社用户"
    assert "资料加载失败" in card.rows[0].lineLabel.text() and card.rows[0].refreshButton.isEnabled()
    assert model.passports()[0].status == "ok"  # A network problem isn't a sign-out.


def test_the_dialog_switches_servers_and_methods_and_pauses_the_qr_code(qtbot, passports, parent):
    server = Server({client.APP_QR_CREATE: ok({"url": "https://user.mihoyo.com/qr?ticket=t1", "ticket": "t1"}),
                     client.APP_QR_QUERY: ok({"status": "Created"})})
    dialog = PassportSignInDialog(PassportModel(store=passports, send=server), parent, send=server)
    qtbot.waitUntil(lambda: dialog.qrPage.timer.isActive(), timeout=3000)
    dialog.serverTabs.setCurrentItem("global")
    assert dialog.stack.currentWidget() is dialog.hoyolabPage and dialog.methodTabs.isHidden()
    assert not dialog.qrPage.timer.isActive()  # No polling for a page that isn't shown.
    dialog.serverTabs.setCurrentItem("cn")
    dialog.methodTabs.setCurrentItem("sms")
    assert dialog.stack.currentWidget() is dialog.smsPage
    dialog.methodTabs.setCurrentItem("qr")
    assert dialog.stack.currentWidget() is dialog.qrPage and dialog.qrPage.timer.isActive()
    dialog.reject()
    assert not dialog.qrPage.timer.isActive()


def test_the_captcha_flow_opens_the_browser_and_returns_the_answer(qtbot):
    import json
    import urllib.request
    opened = []
    flow = passport_dialog.CaptchaFlow(open_url=opened.append)
    raw = json.dumps({"session_id": "s1", "data": {"gt": "g", "challenge": "c", "success": 1}})
    answers = []
    flow.finished.connect(answers.append)
    assert flow.start(raw) and opened and opened[0].startswith("http://127.0.0.1:")
    body = json.dumps({"geetest_challenge": "c", "geetest_validate": "v", "geetest_seccode": "v|jordan"}).encode()
    urllib.request.urlopen(urllib.request.Request(opened[0] + "result", body,
                                                  {"Content-Type": "application/json"}), timeout=5)
    qtbot.waitUntil(lambda: bool(answers), timeout=5000)
    assert answers[0].startswith("s1;")
    assert not flow.start("not a captcha header")
    flow.start(raw)
    flow.cancel()
    qtbot.waitUntil(lambda: len(answers) == 2, timeout=5000)
    assert answers[1] is None


def test_signing_in_with_a_texted_code(qtbot, passports, parent):
    server = Server({client.LOGIN_CAPTCHA: ok({"action_type": "login_by_mobile_captcha", "countdown": 60}),
                     client.LOGIN_BY_MOBILE: ok({"token": {"token_type": 1, "token": "v2_stoken"},
                                                 "user_info": {"aid": "10001", "mid": "mid1"}}),
                     **SIGNED_IN})
    model = PassportModel(store=passports, send=server)
    dialog = PassportSignInDialog(model, parent, send=server, method="sms")
    signed = []
    dialog.signedIn.connect(signed.append)
    page = dialog.smsPage
    qtbot.waitUntil(lambda: dialog.stack.currentWidget() is page, timeout=2000)
    assert not dialog.yesButton.isHidden() and not dialog.yesButton.isEnabled() and not page.sendButton.isEnabled()
    page.phoneEdit.setText("1380000000")
    assert not page.sendButton.isEnabled()  # 10 digits: not a number yet.
    page.phoneEdit.setText("13800000000")
    page.sendButton.click()
    qtbot.waitUntil(lambda: page.action_type == "login_by_mobile_captcha", timeout=3000)
    assert page.left == 60 and not page.sendButton.isEnabled() and "60" in page.sendButton.text()
    page.codeEdit.setText("123456")
    assert dialog.yesButton.isEnabled()
    dialog.validate()  # The dialog's 登录 button.
    qtbot.waitUntil(lambda: bool(signed), timeout=5000)
    qtbot.waitUntil(lambda: not model.busy, timeout=5000)  # The profile load rewrites the saved tokens.
    saved = passports.tokens("cn_10001")
    assert (saved.stuid, saved.mid, saved.stoken) == ("10001", "mid1", "v2_stoken")
    assert dialog.qrPage.done_ and not dialog.qrPage.timer.isActive()  # Closing on success stops the QR too.


def test_a_captcha_before_the_text_goes_through_the_browser_page(qtbot, passports, parent):
    import json
    import threading
    import urllib.request
    aigis = json.dumps({"session_id": "s1", "data": json.dumps({"gt": "g", "challenge": "c", "success": 1})})
    answers = [(200, {"retcode": -3101, "message": "需要验证"}, {}, {"x-rpc-aigis": aigis}),
               (200, ok({"action_type": "login", "countdown": 60}))]
    sent_headers = []

    def send(method, url, headers, params=None, body=None):
        sent_headers.append(headers.get("x-rpc-aigis"))
        return answers.pop(0)

    def solve(url):  # The "browser": answer the captcha on the local page.
        body = json.dumps({"geetest_challenge": "c", "geetest_validate": "v", "geetest_seccode": "v|jordan"}).encode()
        threading.Timer(0.1, lambda: urllib.request.urlopen(
            urllib.request.Request(url + "result", body, {"Content-Type": "application/json"}), timeout=5)).start()

    dialog = PassportSignInDialog(PassportModel(store=passports, send=send), parent, send=send, method="sms",
                                  open_url=solve)
    page = dialog.smsPage
    page.phoneEdit.setText("13800000000")
    page.sendCode()
    qtbot.waitUntil(lambda: page.action_type == "login", timeout=6000)
    assert sent_headers[0] == "" and sent_headers[1].startswith("s1;")  # Sent again with the solved captcha.
    dialog.reject()


def test_a_server_that_keeps_asking_for_captchas_is_stopped(qtbot, passports, parent):
    """Solved captchas the server answers with another captcha: give up after MAX_CAPTCHAS, say why."""
    import json
    import threading
    import urllib.request
    aigis = json.dumps({"session_id": "s1", "data": json.dumps({"gt": "g", "challenge": "c", "success": 1})})
    calls = []

    def send(method, url, headers, params=None, body=None):
        calls.append(headers.get("x-rpc-aigis"))
        return 200, {"retcode": -3101, "message": "需要验证"}, {}, {"x-rpc-aigis": aigis}

    opened = []

    def solve(url):
        opened.append(url)
        body = json.dumps({"geetest_challenge": "c", "geetest_validate": "v", "geetest_seccode": "v|jordan"}).encode()
        threading.Timer(0.1, lambda: urllib.request.urlopen(
            urllib.request.Request(url + "result", body, {"Content-Type": "application/json"}), timeout=5)).start()

    dialog = PassportSignInDialog(PassportModel(store=passports, send=send), parent, send=send, method="sms",
                                  open_url=solve)
    page = dialog.smsPage
    page.phoneEdit.setText("13800000000")
    page.sendCode()
    qtbot.waitUntil(lambda: not page.busy, timeout=15000)
    assert len(opened) == passport_dialog.MAX_CAPTCHAS and len(calls) == passport_dialog.MAX_CAPTCHAS + 1
    assert "仍要求验证" in page.statusLabel.text()
    page.sendCode()  # A new press starts the count again.
    qtbot.waitUntil(lambda: len(opened) == passport_dialog.MAX_CAPTCHAS + 1, timeout=5000)
    dialog.reject()
    from app.common import background
    qtbot.waitUntil(lambda: background.pending() == 0, timeout=5000)  # Nothing answers after the test


def test_a_captcha_that_fails_in_the_browser_says_what_happened(qtbot):
    import json
    import urllib.request
    opened = []
    flow = passport_dialog.CaptchaFlow(open_url=opened.append)
    answers = []
    flow.finished.connect(answers.append)
    flow.start(json.dumps({"session_id": "s1", "data": {"gt": "g", "challenge": "c", "success": 1}}))
    urllib.request.urlopen(urllib.request.Request(opened[0] + "result", b'{"error": 1}',
                                                  {"Content-Type": "application/json"}), timeout=5)
    qtbot.waitUntil(lambda: bool(answers), timeout=5000)
    assert answers[0] is None and "极验" in flow.failure_text()


def test_signing_in_to_hoyolab_with_an_email_check(qtbot, passports, parent):
    import json
    from module.hoyo import hoyolab
    risk = json.dumps({"risk_ticket": "rt1", "verify_str": json.dumps({"ticket": "at1"})})
    answers = {
        hoyolab.APP_LOGIN: [(200, {"retcode": -3239, "message": "需要验证"}, {}, {"x-rpc-verify": risk}),
                            (200, ok({"token": {"token": "os_stoken"}, "user_info": {"aid": "20001", "mid": "osmid"}}))],
        hoyolab.ACTION_TICKET_INFO: (200, ok({"user_info": {"email": "m***@example.com"}, "captcha_sent": False})),
        hoyolab.EMAIL_CAPTCHA: (200, ok({})),
        hoyolab.VERIFY_ACTION: (200, ok({})),
        hoyolab.OS_LTOKEN_BY_STOKEN: (200, ok({"ltoken": "lt"})),
        hoyolab.OS_COOKIE_TOKEN_BY_STOKEN: (200, ok({"cookie_token": "ct"})),
        hoyolab.OS_USER_FULL_INFO: (200, ok({"user_info": {"uid": "20001", "nickname": "Traveler"}})),
        hoyolab.OS_GAME_ROLES: (200, ok({"list": []})),
    }

    def send(method, url, headers, params=None, body=None):
        answer = answers[url]
        return answer.pop(0) if isinstance(answer, list) else answer

    model = PassportModel(store=passports, send=send)
    dialog = PassportSignInDialog(model, parent, send=send, server="global")
    signed = []
    dialog.signedIn.connect(signed.append)
    page = dialog.hoyolabPage
    qtbot.waitUntil(lambda: dialog.stack.currentWidget() is page, timeout=2000)
    assert not dialog.yesButton.isEnabled()
    page.accountEdit.setText("me@example.com")
    page.passwordEdit.setText("pw")
    assert dialog.yesButton.isEnabled() and dialog.yesButton.text() == "登录"
    dialog.validate()
    qtbot.waitUntil(lambda: page.check is not None and not page.busy, timeout=5000)
    assert not page.emailStep.isHidden() and "m***@example.com" in page.emailLabel.text()
    assert dialog.yesButton.text() == "验证并登录"
    page.codeEdit.setText("123456")
    dialog.validate()
    qtbot.waitUntil(lambda: bool(signed), timeout=5000)
    assert signed[0].id == "global_20001" and page.passwordEdit.text() == ""
    qtbot.waitUntil(lambda: not model.busy, timeout=5000)
    assert model.passports()[0].nickname == "Traveler" and model.passports()[0].server == "global"


def test_a_refresh_keeps_working_cookies_and_only_renews_lapsed_ones(qtbot, passports):
    passports.save("cn", TOKENS, client.Profile("10001", "旧昵称", ""), [ROLE])
    profile = ok({"user_info": {"uid": "10001", "nickname": "新昵称"}})
    roles = SIGNED_IN[client.GAME_ROLES]
    server = Server({client.USER_FULL_INFO: profile, client.GAME_ROLES: roles})  # No exchange answers at all.
    model = PassportModel(store=passports, send=server)
    model.refresh("cn_10001")
    qtbot.waitUntil(lambda: not model.busy and model.passports()[0].nickname == "新昵称", timeout=3000)
    assert client.COOKIE_TOKEN_BY_STOKEN not in server.asked  # The saved cookies still worked.
    lapsed = Server({client.USER_FULL_INFO: [{"retcode": -100, "message": "登录失效"}, profile],
                     client.GAME_ROLES: roles,
                     client.COOKIE_TOKEN_BY_STOKEN: ok({"uid": "10001", "cookie_token": "ct2"}),
                     client.LTOKEN_BY_STOKEN: ok({"ltoken": "lt2"})})
    model._send = lapsed
    model.refresh("cn_10001")
    qtbot.waitUntil(lambda: not model.busy and passports.tokens("cn_10001").cookie_token == "ct2", timeout=3000)
    assert lapsed.asked.count(client.COOKIE_TOKEN_BY_STOKEN) == 1 and model.passports()[0].status == "ok"


class FakeWindow:
    """Stands in for the Google / Apple sign-in window process: answers with `output` when read."""

    def __init__(self, output):
        import io
        self.stdout, self.stdin, self.returncode = io.BytesIO(output), io.BytesIO(), 0

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return 0

    def kill(self):
        pass


def test_hoyolab_signs_in_with_google_through_its_own_window(qtbot, passports, parent):
    from module.hoyo import hoyolab
    answers = {
        hoyolab.APP_LOGIN_THIRD_PARTY: (200, ok({"token": {"token": "os_stoken"},
                                                 "user_info": {"aid": "20002", "mid": "osmid"}})),
        hoyolab.OS_LTOKEN_BY_STOKEN: (200, ok({"ltoken": "lt"})),
        hoyolab.OS_COOKIE_TOKEN_BY_STOKEN: (200, ok({"cookie_token": "ct"})),
        hoyolab.OS_USER_FULL_INFO: (200, ok({"user_info": {"uid": "20002", "nickname": "Googler"}})),
        hoyolab.OS_GAME_ROLES: (200, ok({"list": []})),
    }
    sent = []

    def send(method, url, headers, params=None, body=None):
        sent.append((url, body))
        return answers[url]
    windows = []

    def launch(provider, language):
        windows.append(provider)
        return FakeWindow(b'{"token": "from-google"}\n' if len(windows) > 1 else b'{"cancelled": true}\n')

    model = PassportModel(store=passports, send=send)
    dialog = PassportSignInDialog(model, parent, send=send, server="global", launch_oauth=launch, oauth_missing="")
    signed = []
    dialog.signedIn.connect(signed.append)
    page = dialog.hoyolabPage
    assert not page.providerButtons["google"].isHidden() and page.thirdPartyLabel.isHidden()
    page.providerButtons["google"].click()      # Closed by the user: back to where it was
    qtbot.waitUntil(lambda: not page.busy, timeout=3000)
    assert "Google" in page.statusLabel.text() and not signed and not sent
    page.providerButtons["google"].click()
    qtbot.waitUntil(lambda: bool(signed), timeout=5000)
    assert windows == ["google", "google"] and signed[0].id == "global_20002"
    import json
    assert json.loads(sent[0][1]) == {"thirdparty_type": "gl", "token": "from-google"}
    assert page.thirdParty is None              # The provider's token isn't kept
    qtbot.waitUntil(lambda: not model.busy, timeout=5000)   # The profile loads in the background; let it end


def test_without_webview2_hoyolab_points_to_the_password_sign_in(qtbot, passports, parent):
    launched = []
    dialog = PassportSignInDialog(PassportModel(store=passports, send=lambda *a, **k: None), parent,
                                  server="global", launch_oauth=launched.append, oauth_missing="runtime")
    page = dialog.hoyolabPage
    assert page.providerButtons["apple"].isHidden() and not page.thirdPartyLabel.isHidden()
    assert "WebView2" in page.thirdPartyLabel.text() and not page.accountButton.isHidden()
    page.startThirdParty("apple")
    assert not launched and not page.busy


def test_a_window_that_cant_start_or_times_out_says_so(qtbot, passports, parent):
    def broken(provider, language):
        raise OSError("no")
    dialog = PassportSignInDialog(PassportModel(store=passports, send=lambda *a, **k: None), parent,
                                  server="global", launch_oauth=broken, oauth_missing="")
    page = dialog.hoyolabPage
    page.startThirdParty("facebook")
    assert not page.busy and "Facebook" in page.statusLabel.text() and page.providerButtons["facebook"].isEnabled()
    page.oauth._launch = lambda provider, language: FakeWindow(b'{"error": "timeout"}\n')
    page.startThirdParty("twitter")
    qtbot.waitUntil(lambda: not page.busy, timeout=3000)
    assert page.statusLabel.text() and page.thirdParty is None
