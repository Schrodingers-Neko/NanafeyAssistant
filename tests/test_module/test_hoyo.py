import hashlib
import json

import pytest

from module.hoyo import client, store
from module.hoyo.client import Device, HoyoError, QrCode, Tokens

DEVICE = Device("0" * 32)
TOKENS = Tokens("10001", "mid1", "v2_stoken", "ctoken", "ltoken")


class Server:
    """Answers by URL; records what was sent."""

    def __init__(self, answers):
        self.answers, self.sent = answers, []

    def __call__(self, method, url, headers, params, body):
        self.sent.append((method, url, headers, params, body))
        answer = self.answers[url]
        answer = answer.pop(0) if isinstance(answer, list) else answer
        return (200, answer) if isinstance(answer, dict) else answer


def ok(data):
    return {"retcode": 0, "message": "OK", "data": data}


def test_ds_signatures_have_the_documented_shape():
    t, r, digest = client.ds_gen2("salt", '{"a":1}').split(",")
    assert len(r) == 6 and digest == hashlib.md5(f'salt=salt&t={t}&r={r}&b={{"a":1}}&q='.encode()).hexdigest()
    t, r, digest = client.ds_plain("salt").split(",")
    assert 100000 <= int(r) <= 200000 and digest == hashlib.md5(f"salt=salt&t={t}&r={r}".encode()).hexdigest()


def test_qr_sign_in_runs_to_tokens():
    server = Server({
        client.APP_QR_CREATE: ok({"url": "https://user.mihoyo.com/qr?ticket=t1", "ticket": "t1"}),
        client.APP_QR_QUERY: [ok({"status": "Created"}), ok({"status": "Scanned"}),
                              ok({"status": "Confirmed", "user_info": {"aid": "10001", "mid": "mid1"},
                                  "tokens": [{"token_type": 1, "token": "v2_stoken"}]})],
        client.COOKIE_TOKEN_BY_STOKEN: ok({"uid": "10001", "cookie_token": "ctoken"}),
        client.LTOKEN_BY_STOKEN: ok({"ltoken": "ltoken"}),
    })
    qr = client.create_qr(DEVICE, send=server)
    assert qr == QrCode("https://user.mihoyo.com/qr?ticket=t1", "t1")
    assert [client.poll_qr(DEVICE, qr, send=server).state for _ in range(2)] == ["created", "scanned"]
    done = client.poll_qr(DEVICE, qr, send=server)
    assert done.state == "confirmed" and done.tokens == Tokens("10001", "mid1", "v2_stoken")
    assert "v2_stoken" not in repr(done)  # Tokens stay out of reprs (and so out of logs).
    tokens = client.exchange_web_tokens(DEVICE, done.tokens, send=server)
    assert tokens == TOKENS
    method, url, headers, _params, body = server.sent[0]
    assert headers["x-rpc-app_id"] == client.APP_ID_PASSPORT and headers["x-rpc-device_id"] == DEVICE.device_id
    assert json.loads(body) == {}
    assert server.sent[-1][2]["Cookie"] == "mid=mid1; stoken=v2_stoken; stuid=10001"


def test_refused_exchange_falls_back_to_a_web_qr_sign_in():
    refused = {"retcode": -464, "message": "请使用最新版本"}
    server = Server({
        client.COOKIE_TOKEN_BY_STOKEN: refused, client.LTOKEN_BY_STOKEN: refused,
        client.WEB_QR_CREATE: ok({"ticket": "w1"}), client.APP_QR_SCAN: ok({}), client.APP_QR_CONFIRM: ok({}),
        client.WEB_QR_QUERY: [ok({"status": "Scanned"}),
                              (200, ok({"status": "Confirmed"}), {"cookie_token_v2": "ct2", "ltoken_v2": "lt2",
                                                                  "account_id_v2": "10001"})],
    })
    tokens = client.exchange_web_tokens(DEVICE, Tokens("10001", "mid1", "v2_stoken"), send=server,
                                        sleep=lambda s: None)
    assert (tokens.cookie_token, tokens.ltoken, tokens.v2) == ("ct2", "lt2", True)
    assert "ltoken_v2=lt2" in tokens.web_cookie() and "account_mid_v2=mid1" in tokens.web_cookie()
    scan = next(sent for sent in server.sent if sent[1] == client.APP_QR_SCAN)
    assert scan[2]["Cookie"] == "stoken=v2_stoken; mid=mid1" and json.loads(scan[4])["token_types"] == ["4"]
    assert "ct2" not in repr(tokens)


def test_expired_qr_and_errors_never_echo_secrets():
    server = Server({client.APP_QR_QUERY: {"retcode": -3501, "message": "expired"}})
    assert client.poll_qr(DEVICE, QrCode("u", "t"), send=server).state == "expired"
    server = Server({client.AUTH_TICKET_BY_GAME_BIZ: {"retcode": -1, "message": "game not supported"}})
    with pytest.raises(HoyoError) as error:
        client.auth_ticket(TOKENS, "abc_cn", send=server)
    assert error.value.code == -1 and "v2_stoken" not in str(error.value) and "game not supported" in str(error.value)

    def broken(*args):
        raise ConnectionError("stoken=v2_stoken")  # Even a library error that quotes secrets.
    with pytest.raises(HoyoError) as error:
        client.profile(TOKENS, send=broken)
    assert "v2_stoken" not in str(error.value)


def test_failed_requests_are_logged_without_secrets(monkeypatch):
    """The log says which step failed and the server's retcode and message; never a phone number or token."""
    from module.logger import log
    lines = []
    monkeypatch.setattr(log, "warning", lambda text, *args, **kwargs: lines.append(text))
    aigis = '{"session_id": "s1", "data": {"gt": "g", "challenge": "c"}}'

    def asks(method, url, headers, params=None, body=None):
        return 200, {"retcode": -3101, "message": "risk"}, {}, {"x-rpc-aigis": aigis}
    with pytest.raises(client.CaptchaRequired):
        client.send_sms_code(DEVICE, "13800000000", aigis="s1;answer", send=asks)
    server = Server({client.AUTH_TICKET_BY_GAME_BIZ: {"retcode": -1, "message": "game not supported"}})
    with pytest.raises(HoyoError):
        client.auth_ticket(TOKENS, "abc_cn", send=server)
    assert "-3101" in lines[0] and "risk" in lines[0] and "是" in lines[0]
    assert "game not supported" in lines[1]
    refused = Server({client.COOKIE_TOKEN_BY_STOKEN: {"retcode": -464, "message": "latest version"}})
    with pytest.raises(HoyoError):
        client._call(refused, "GET", client.COOKIE_TOKEN_BY_STOKEN, {}, what="x",
                     expected=client.WEB_TOKENS_REFUSED)
    assert len(lines) == 2  # The expected refusal, worked around by the web QR route, isn't a warning.
    expired = Server({client.APP_QR_QUERY: {"retcode": -3501, "message": "expired"}})
    assert client.poll_qr(DEVICE, QrCode("u", "t"), send=expired).state == "expired"
    assert len(lines) == 2  # Nor is a QR code running out; the dialog makes a new one.
    assert not any(secret in line for line in lines for secret in ("13800000000", "v2_stoken", "s1;answer"))


def test_profile_roles_and_ticket():
    server = Server({
        client.USER_FULL_INFO: ok({"user_info": {"uid": "10001", "nickname": "测试昵称", "avatar_url": "https://a/1.png",
                                                 "pendant": "https://a/p.png", "ip_region": "上海"}}),
        client.GAME_ROLES: ok({"list": [{"game_biz": "abc_cn", "region": "abc_cn01", "game_uid": "123456789",
                                         "nickname": "因缘师", "level": 12, "region_name": "官服"},
                                        {"game_biz": "hk4e_cn", "region": "cn_gf01", "game_uid": "", "nickname": "x"}]}),
        client.AUTH_TICKET_BY_GAME_BIZ: ok({"ticket": "ticket1"}),
    })
    assert client.profile(TOKENS, send=server).nickname == "测试昵称"
    found = client.roles(TOKENS, send=server)
    assert [role.game_biz for role in found] == ["abc_cn"] and found[0].level == 12  # Empty UIDs dropped.
    assert client.auth_ticket(TOKENS, "abc_cn", send=server) == "ticket1"
    body = json.loads(server.sent[-1][4])
    assert body == {"game_biz": "abc_cn", "mid": "mid1", "stoken": "v2_stoken", "uid": 10001}
    assert server.sent[-1][2]["x-rpc-app_id"] == client.APP_ID_GAME_COMBO


def test_store_keeps_secrets_encrypted_and_listing_safe(tmp_path):
    protect = lambda data: b"sealed:" + data[::-1]  # noqa: E731 - stand-in for DPAPI
    unprotect = lambda data: data[len(b"sealed:"):][::-1]  # noqa: E731
    passports = store.PassportStore(tmp_path, protect=protect, unprotect=unprotect)
    device = passports.device()
    assert passports.device() == device and len(device.device_id) == 32
    role = client.Role("abc_cn", "abc_cn01", "123456789", "因缘师", 12)
    saved = passports.save("cn", TOKENS, client.Profile("10001", "测试昵称", "https://a/1.png"), [role])
    assert saved.id == "cn_10001" and saved.nickname == "测试昵称" and saved.roles_for("abc_cn") == (role,)
    assert passports.tokens("cn_10001") == TOKENS
    assert b"v2_stoken" not in (tmp_path / "passports" / "cn_10001.bin").read_bytes()
    assert "v2_stoken" not in (tmp_path / "passports.yaml").read_text(encoding="utf-8")
    passports.mark_expired("cn_10001")
    assert passports.get("cn_10001").status == "expired"
    assert passports.save("cn", TOKENS).status == "ok" and passports.get("cn_10001").nickname == "测试昵称"
    passports.remove("cn_10001")
    assert passports.list() == () and passports.tokens("cn_10001") is None
    assert passports.tokens("../x") is None  # Anything but "<server>_<digits>" is never read.
    with pytest.raises(ValueError):
        passports.save("cn", Tokens("../x", "m", "s"))


def test_sms_sign_in_sends_the_number_encrypted_and_returns_tokens():
    server = Server({
        client.LOGIN_CAPTCHA: ok({"action_type": "login_by_mobile_captcha", "countdown": 60}),
        client.LOGIN_BY_MOBILE: ok({"token": {"token_type": 1, "token": "v2_stoken"},
                                    "user_info": {"aid": "10001", "mid": "mid1"}}),
    })
    sent = client.send_sms_code(DEVICE, "13800000000", send=server)
    assert sent == client.SmsCode("login_by_mobile_captcha", 60)
    tokens = client.sign_in_with_sms(DEVICE, "13800000000", "123456", sent.action_type, send=server)
    assert tokens == Tokens("10001", "mid1", "v2_stoken")
    for _method, url, headers, _params, body in server.sent:
        # Encrypted, never in plain text. Compare whole values: random base64 can contain "+86" by chance.
        values = [str(value) for value in json.loads(body).values()] if body else []
        assert "13800000000" not in body and not any(value in ("+86", "86") for value in values)
        assert headers["x-rpc-app_id"] == client.APP_ID_PASSPORT and "Cookie" not in headers
    assert json.loads(server.sent[1][4])["captcha"] == "123456"
    assert "13800000000" not in repr(tokens)


def test_a_captcha_request_carries_the_aigis_header_back():
    aigis = json.dumps({"session_id": "s1", "mmt_type": 1, "data": json.dumps({"gt": "g", "challenge": "c"})})
    server = Server({client.LOGIN_CAPTCHA: [(200, {"retcode": -3101, "message": "需要验证"}, {}, {"x-rpc-aigis": aigis}),
                                            ok({"action_type": "login"})]})
    with pytest.raises(client.CaptchaRequired) as caught:
        client.send_sms_code(DEVICE, "13800000000", send=server)
    assert caught.value.aigis == aigis and caught.value.code == -3101
    assert client.send_sms_code(DEVICE, "13800000000", aigis="s1;answer", send=server).action_type == "login"
    assert server.sent[-1][2]["x-rpc-aigis"] == "s1;answer"


def test_a_wrong_code_reports_miyoushes_message_without_the_code():
    server = Server({client.LOGIN_BY_MOBILE: {"retcode": -3205, "message": "验证码错误"}})
    with pytest.raises(client.HoyoError) as caught:
        client.sign_in_with_sms(DEVICE, "13800000000", "654321", "login", send=server)
    assert "验证码错误" in str(caught.value) and "654321" not in str(caught.value)
    assert "13800000000" not in str(caught.value)
