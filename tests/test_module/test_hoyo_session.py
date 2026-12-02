"""module.hoyo.session: refresh by expiry, for both servers, against fakes."""
import pytest

from module.hoyo import client, hoyolab, session, store
from module.hoyo.client import Profile, Tokens


class Server:
    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def __call__(self, method, url, headers, params=None, body=None):
        self.asked.append(url)
        answer = self.answers[url]
        answer = answer.pop(0) if isinstance(answer, list) else answer
        return 200, answer


def ok(data=None):
    return {"retcode": 0, "data": data or {}}


REFUSED = {"retcode": -100, "message": "登录失效"}


@pytest.fixture
def passports(tmp_path):
    return store.PassportStore(tmp_path, protect=lambda d: d[::-1], unprotect=lambda d: d[::-1])


def test_a_hoyolab_sign_in_renews_its_cookies_through_hoyolab(passports):
    passports.save("global", Tokens("20001", "osmid", "os_stoken", "old_ct", "old_lt", v2=True), Profile("20001", "A", ""))
    server = Server({hoyolab.OS_USER_FULL_INFO: [REFUSED, ok({"user_info": {"nickname": "B"}})],
                     hoyolab.OS_GAME_ROLES: ok({"list": []}),
                     hoyolab.OS_LTOKEN_BY_STOKEN: ok({"ltoken": "lt"}),
                     hoyolab.OS_COOKIE_TOKEN_BY_STOKEN: ok({"cookie_token": "ct"})})
    saved = session.refresh(passports, "global_20001", send=server)
    assert saved.nickname == "B" and passports.tokens("global_20001").cookie_token == "ct"
    assert client.COOKIE_TOKEN_BY_STOKEN not in server.asked  # Never Miyoushe's servers for a HoYoLAB sign-in.


def test_a_refused_stoken_is_signed_out_and_other_errors_are_not(passports):
    passports.save("global", Tokens("20001", "osmid", "os_stoken"))
    with pytest.raises(session.SignedOut):
        session.refresh(passports, "global_20001", send=Server({hoyolab.OS_LTOKEN_BY_STOKEN: REFUSED}))
    busy = {"retcode": -1, "message": "系统繁忙"}
    with pytest.raises(client.HoyoError) as caught:
        session.refresh(passports, "global_20001", send=Server({hoyolab.OS_LTOKEN_BY_STOKEN: busy}))
    assert not isinstance(caught.value, session.SignedOut)
    with pytest.raises(client.HoyoError):
        session.refresh(passports, "cn_404", send=Server({}))
