"""module.hoyo.hoyolab against a fake HoYoverse: nothing here reaches the network."""
import json

import pytest

from module.hoyo import client, hoyolab
from module.hoyo.client import Device, Tokens

DEVICE = Device("0" * 32)
RISK = json.dumps({"risk_ticket": "rt1", "verify_str": json.dumps({"ticket": "at1", "verify_type": 1})})


class Server:
    def __init__(self, answers):
        self.answers, self.sent = answers, []

    def __call__(self, method, url, headers, params=None, body=None):
        self.sent.append((url, headers, params, body))
        answer = self.answers[url]
        answer = answer.pop(0) if isinstance(answer, list) else answer
        return answer if isinstance(answer, tuple) else (200, answer)


def ok(data=None):
    return {"retcode": 0, "message": "OK", "data": data or {}}


LOGGED_IN = ok({"token": {"token_type": 1, "token": "os_stoken"}, "user_info": {"aid": "20001", "mid": "osmid"}})


def test_password_sign_in_sends_nothing_in_plain_text_and_keeps_the_device_stable():
    server = Server({hoyolab.APP_LOGIN: LOGGED_IN})
    tokens = hoyolab.sign_in_with_password(DEVICE, "me@example.com", "hunter2!", send=server)
    assert tokens == Tokens("20001", "osmid", "os_stoken")
    url, headers, _params, body = server.sent[0]
    assert "me@example.com" not in body and "hunter2!" not in body
    assert headers["x-rpc-app_id"] == hoyolab.APP_ID_HYP_OS and len(headers["x-rpc-device_id"]) == 53
    hoyolab.sign_in_with_password(DEVICE, "me@example.com", "hunter2!", send=server)
    assert server.sent[1][1]["x-rpc-device_id"] == headers["x-rpc-device_id"]  # Same device each time.


def test_a_new_device_goes_through_the_email_check():
    server = Server({
        hoyolab.APP_LOGIN: [(200, {"retcode": -3239, "message": "需要验证"}, {}, {"x-rpc-verify": RISK}), LOGGED_IN],
        hoyolab.ACTION_TICKET_INFO: ok({"user_info": {"email": "m***@example.com"}, "captcha_sent": False}),
        hoyolab.EMAIL_CAPTCHA: ok(),
        hoyolab.VERIFY_ACTION: ok(),
    })
    with pytest.raises(client.VerificationRequired) as caught:
        hoyolab.sign_in_with_password(DEVICE, "me@example.com", "pw", send=server)
    check = hoyolab.email_check(DEVICE, caught.value.risk, send=server)
    assert (check.ticket, check.email, check.sent) == ("at1", "m***@example.com", False)
    hoyolab.send_email_code(DEVICE, check, send=server)
    verify = hoyolab.verify_email_code(DEVICE, check, "123456", send=server)
    assert json.loads(verify) == {"risk_ticket": "rt1", "verify_str": None}
    body = json.loads(server.sent[3][3])
    assert body == {"action_type": "verify_for_component", "action_ticket": "at1", "email_captcha": "123456",
                    "verify_method": 2}
    tokens = hoyolab.sign_in_with_password(DEVICE, "me@example.com", "pw", verify=verify, send=server)
    assert tokens.stoken == "os_stoken" and server.sent[-1][1]["x-rpc-verify"] == verify
    assert hoyolab.parse_risk("nonsense") is None


def test_after_signing_in_cookies_profile_and_roles_come_from_hoyolab():
    server = Server({
        hoyolab.OS_LTOKEN_BY_STOKEN: ok({"ltoken": "lt"}),
        hoyolab.OS_COOKIE_TOKEN_BY_STOKEN: ok({"cookie_token": "ct", "uid": "20001"}),
        hoyolab.OS_USER_FULL_INFO: ok({"user_info": {"uid": "20001", "nickname": "Traveler", "avatar_url": "https://a/os.png"}}),
        hoyolab.OS_GAME_ROLES: ok({"list": [{"game_biz": "hk4e_global", "region": "os_usa", "game_uid": "600000001",
                                             "nickname": "x", "level": 60, "region_name": "America"}]}),
    })
    tokens = hoyolab.exchange_web_tokens(DEVICE, Tokens("20001", "osmid", "os_stoken"), send=server)
    assert (tokens.ltoken, tokens.cookie_token, tokens.v2) == ("lt", "ct", True)
    assert server.sent[0][1]["Cookie"] == "mid=osmid; stoken=os_stoken; stuid=20001"
    assert hoyolab.profile(DEVICE, tokens, send=server).nickname == "Traveler"
    assert [r.game_uid for r in hoyolab.roles(DEVICE, tokens, send=server)] == ["600000001"]
    assert "ltoken_v2=lt" in server.sent[-1][1]["Cookie"]


def test_a_wrong_password_reports_hoyoverses_message_without_the_password():
    server = Server({hoyolab.APP_LOGIN: {"retcode": -3208, "message": "账号或密码错误"}})
    with pytest.raises(client.HoyoError) as caught:
        hoyolab.sign_in_with_password(DEVICE, "me@example.com", "hunter2!", send=server)
    assert "账号或密码错误" in str(caught.value) and "hunter2!" not in str(caught.value)


def test_a_google_or_apple_sign_in_sends_hoyoverses_token_and_gets_an_stoken():
    server = Server({hoyolab.APP_LOGIN_THIRD_PARTY: [
        (200, {"retcode": -3239, "message": "需要验证"}, {}, {"x-rpc-verify": RISK}), LOGGED_IN]})
    with pytest.raises(client.VerificationRequired):
        hoyolab.sign_in_with_third_party(DEVICE, "gl", "google-token", send=server)
    tokens = hoyolab.sign_in_with_third_party(DEVICE, "gl", "google-token", verify="checked", send=server)
    assert tokens == Tokens("20001", "osmid", "os_stoken")
    _url, headers, _params, body = server.sent[-1]
    assert json.loads(body) == {"thirdparty_type": "gl", "token": "google-token"}
    assert headers["x-rpc-verify"] == "checked" and headers["x-rpc-app_id"] == hoyolab.APP_ID_HYP_OS
