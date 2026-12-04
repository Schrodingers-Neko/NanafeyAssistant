"""module.hoyo.checkin: daily sign-in rewards against a fake Miyoushe / HoYoLAB. Nothing reaches the network."""
import json
from datetime import datetime, timezone

import pytest

from module.hoyo import checkin, client, hoyolab, store
from module.hoyo.client import Profile, Role, Tokens

GI = Role("hk4e_cn", "cn_gf01", "100000001", "旅行者", 60)
SR = Role("hkrpg_cn", "prod_gf_cn", "100000002", "开拓者", 70)
BH3 = Role("bh3_cn", "pc01", "100000003", "舰长", 88)
HNA = Role("abc_cn", "prod_cb301_cn", "100000004", "因缘师", 38)   # No check-in event yet
PROFILE = client.USER_FULL_INFO, client.GAME_ROLES


def ok(data=None):
    return {"retcode": 0, "message": "OK", "data": data or {}}


def roles_answer(*roles):
    return ok({"list": [{"game_biz": r.game_biz, "region": r.region, "game_uid": r.game_uid, "nickname": r.nickname,
                         "level": r.level} for r in roles]})


class Site:
    """Answers each game's info / sign / home by URL and act_id, and the profile and roles calls."""

    def __init__(self, roles, signed=(), sign_answers=None, info_answers=None):
        self.signed = set(signed)                 # game_biz already signed today
        self.sign_answers = sign_answers or {}    # game_biz -> retcode answer to /sign
        self.info_answers = info_answers or {}    # game_biz -> answer to /info
        self.roles = roles
        self.calls = []

    def game_of(self, url, params, body):
        act = (params or {}).get("act_id") or json.loads(body or "{}").get("act_id")
        return next(g.key for g in checkin.GAMES.values() if g.act_id == act and url.startswith(g.base))

    def __call__(self, method, url, headers, params=None, body=None):
        self.calls.append((method, url, headers, params, body))
        if url in (client.USER_FULL_INFO, hoyolab.OS_USER_FULL_INFO):
            return 200, ok({"user_info": {"uid": "10001", "nickname": "测试"}})
        if url in (client.GAME_ROLES, hoyolab.OS_GAME_ROLES):
            return 200, roles_answer(*self.roles)
        game = self.game_of(url, params, body)
        if url.endswith("/info"):
            if game in self.info_answers:
                return 200, self.info_answers[game]
            signed = game in self.signed
            return 200, ok({"is_sign": signed, "total_sign_day": 5 if signed else 4, "first_bind": False})
        if url.endswith("/sign"):
            answer = self.sign_answers.get(game)
            if answer is None:
                self.signed.add(game)
                answer = ok({"code": "ok", "risk_code": 0, "gt": "", "success": 0})
            elif answer.get("retcode") == -5003:   # Signed elsewhere in the meantime
                self.signed.add(game)
            return 200, answer
        if url.endswith("/home"):
            return 200, ok({"awards": [{"name": f"奖励{day}", "cnt": day * 10} for day in range(1, 32)]})
        raise AssertionError(url)


@pytest.fixture
def passports(tmp_path):
    return store.PassportStore(tmp_path, protect=lambda d: d[::-1], unprotect=lambda d: d[::-1])


def sign_in(passports, *roles, server="cn"):
    tokens = Tokens("10001", "mid1", "stoken", "ct", "lt", v2=True)
    return passports.save(server, tokens, Profile("10001", "测试", ""), roles)


def run(passports, site, pid="cn_10001", **kw):
    sleeps = []
    results = checkin.check_in(passports, pid, send=site, sleep=sleeps.append, rand=lambda a, b: a, **kw)
    return results, sleeps


def test_every_game_with_a_check_in_is_signed_and_the_rest_left_alone(passports):
    sign_in(passports, GI, SR, BH3, HNA)
    site = Site([GI, SR, BH3, HNA], signed={"hkrpg_cn"})
    results, sleeps = run(passports, site)
    by_game = {r.game: r for r in results}
    assert set(by_game) == {"hk4e_cn", "hkrpg_cn", "bh3_cn"}       # Nexus Anima has no event yet
    assert by_game["hk4e_cn"].state == "signed" and by_game["hk4e_cn"].days == 5
    assert by_game["hk4e_cn"].reward == "奖励5 ×50"
    assert by_game["hkrpg_cn"].state == "already" and by_game["hkrpg_cn"].reward == "奖励5 ×50"
    assert all(r.ok for r in results) and checkin.summary(results) == (3, 3)
    signs = [c for c in site.calls if c[1].endswith("/sign")]
    assert len(signs) == 2                                          # Not for the one already signed
    method, url, headers, _params, body = signs[0]
    assert json.loads(body) == {"act_id": checkin.GAMES["hk4e_cn"].act_id, "region": "cn_gf01", "uid": "100000001"}
    assert headers["x-rpc-signgame"] == "hk4e" and headers["DS"].count(",") == 2
    assert "ltoken_v2=lt" in headers["Cookie"] and "stoken" not in headers["Cookie"]
    assert 2.0 in sleeps and all(s <= checkin.MAX_WAIT for s in sleeps)   # Paced between characters


def test_petit_planet_is_signed_on_its_own_event(passports):
    hyg = Role("hyg_cn", "prod_gf_cn", "100000005", "旅人", 12)
    sign_in(passports, hyg)
    site = Site([hyg])
    (result,), _sleeps = run(passports, site)
    assert result.game == "hyg_cn" and result.state == "signed" and result.reward == "奖励5 ×50"
    calls = [c for c in site.calls if "/event/" in c[1]]
    assert [c[1].rsplit("/", 1)[1] for c in calls] == ["info", "sign", "info", "home"]
    assert all(c[1].startswith("https://api-takumi.mihoyo.com/event/luna/hyg/") for c in calls)
    assert all(c[2]["x-rpc-signgame"] == "hyg" for c in calls)
    assert json.loads(calls[1][4]) == {"act_id": "e202611241658231", "region": "prod_gf_cn", "uid": "100000005"}


def test_the_users_choice_of_games_is_followed(passports):
    sign_in(passports, GI, SR, BH3)
    passports.set_checkin("cn_10001", ["bh3_cn"])
    assert passports.get("cn_10001").checkin == ("bh3_cn",)
    results, _ = run(passports, Site([GI, SR, BH3]))
    assert [r.game for r in results] == ["bh3_cn"]
    results, _ = run(passports, Site([GI, SR, BH3]), games={"hk4e_cn"})   # "Check in now" for one game
    assert [r.game for r in results] == ["hk4e_cn"]
    passports.set_checkin("cn_10001", [])
    assert run(passports, Site([GI]))[0] == []
    passports.set_checkin("cn_10001", None)
    assert passports.get("cn_10001").checkin is None
    passports.set_checkin("cn_10001", ["hk4e_cn", checkin.role_key(BH3)])   # A game and one character
    results, _ = run(passports, Site([GI, SR, BH3]))
    assert sorted(r.game for r in results) == ["bh3_cn", "hk4e_cn"]


def test_one_games_problem_never_stops_the_others(passports):
    sign_in(passports, GI, SR, BH3)
    site = Site([GI, SR, BH3], sign_answers={
        "hk4e_cn": ok({"code": "ok", "risk_code": 375, "gt": "abc", "challenge": "x", "success": 1}),
        "hkrpg_cn": {"retcode": -5003, "message": "旅行者，你已经签到过了~"},
    }, info_answers={"bh3_cn": {"retcode": -1, "message": "活动太火爆了"}})
    results, _ = run(passports, site)
    by_game = {r.game: r for r in results}
    assert by_game["hk4e_cn"].state == "captcha"
    assert by_game["hkrpg_cn"].state == "already"
    assert by_game["bh3_cn"].state == "failed" and "活动太火爆了" in by_game["bh3_cn"].message
    assert checkin.summary(results) == (1, 3)


def test_first_bind_and_a_network_error_are_reported_per_game(passports):
    sign_in(passports, GI, SR)
    site = Site([GI, SR], info_answers={"hk4e_cn": ok({"is_sign": False, "first_bind": True})})
    original = site.__call__

    def flaky(method, url, headers, params=None, body=None):
        if url.endswith("/info") and site.game_of(url, params, body) == "hkrpg_cn":
            raise ConnectionError("down")
        return original(method, url, headers, params, body)
    results = checkin.check_in(passports, "cn_10001", send=flaky, sleep=lambda s: None, rand=lambda a, b: a)
    by_game = {r.game: r for r in results}
    assert by_game["hk4e_cn"].state == "first_bind" and by_game["hkrpg_cn"].state == "failed"
    assert "ConnectionError" in by_game["hkrpg_cn"].message


def test_too_many_requests_waits_a_little_then_gives_up(passports):
    sign_in(passports, GI)
    busy = {"retcode": -500004, "message": "请求过于频繁"}
    site = Site([GI], info_answers={"hk4e_cn": busy})
    results, sleeps = run(passports, site)
    assert results[0].state == "failed" and "频繁" in results[0].message
    infos = [c for c in site.calls if c[1].endswith("/info")]
    assert len(infos) == checkin.MAX_WAITS + 1 and max(sleeps) <= checkin.MAX_WAIT


def test_a_signed_out_sign_in_is_one_result_and_marked(passports):
    sign_in(passports, GI)

    def refused(method, url, headers, params=None, body=None):
        return 200, {"retcode": -100, "message": "登录失效"}
    results = checkin.check_in(passports, "cn_10001", send=refused, sleep=lambda s: None)
    assert [(r.game, r.state) for r in results] == [("", "expired")]
    assert passports.get("cn_10001").status == "expired"


def test_hoyolab_games_go_to_hoyolab(passports):
    gi = Role("hk4e_global", "os_asia", "800000001", "Traveler", 60)
    zzz = Role("nap_global", "prod_gf_jp", "1300000002", "Proxy", 40)
    planet = Role("hyg_global", "os_usa", "1500000003", "Planet Tender", 8)
    sign_in(passports, gi, zzz, planet, server="global")
    site = Site([gi, zzz, planet])
    results, _ = run(passports, site, pid="global_10001")
    assert {r.game: r.state for r in results} == {"hk4e_global": "signed", "nap_global": "signed",
                                                  "hyg_global": "signed"}
    urls = {c[1] for c in site.calls if c[1].endswith("/sign")}
    assert urls == {"https://sg-hk4e-api.hoyoverse.com/event/sol/sign",
                    "https://sg-public-api.hoyolab.com/event/luna/zzz/os/sign",
                    "https://sg-act-public-api.hoyolab.com/event/luna/hyg/os/sign"}
    planet_calls = [c for c in site.calls if "/luna/hyg/os/" in c[1]]
    assert planet_calls and all(c[2]["x-rpc-signgame"] == "hyg" for c in planet_calls)
    assert all("act.hoyolab.com" in c[2]["Origin"] for c in site.calls if "/event/" in c[1])
    assert not checkin.supported("global", "hk4e_cn") and checkin.supported("cn", "bh3_cn")


def test_the_journal_keeps_todays_results_per_sign_in(passports, tmp_path):
    journal = checkin.journal(passports)
    assert journal.results("cn_10001") is None and not journal.done_today("cn_10001")
    journal.record("cn_10001", [checkin.Result("hk4e_cn", "1", "cn_gf01", "signed", 5, "原石 ×60")])
    assert journal.results("cn_10001")[0].reward == "原石 ×60" and journal.done_today("cn_10001")
    journal.record("cn_10001", [checkin.Result("hk4e_cn", "1", "cn_gf01", "failed", message="网络错误")])
    assert not journal.done_today("cn_10001")                       # Worth another try later today
    journal.record("cn_10001", [checkin.Result("hk4e_cn", "1", "cn_gf01", "captcha")])
    assert journal.done_today("cn_10001")                           # Needs the user; don't keep trying
    assert journal.results("cn_10001", day="2000-01-01") is None
    journal.forget("cn_10001")
    assert journal.results("cn_10001") is None
    (tmp_path / "passports").mkdir(exist_ok=True)
    journal.path.write_text("not json", encoding="utf-8")
    assert journal.results("cn_10001") is None


def test_the_day_rolls_over_at_midnight_beijing_time():
    assert checkin.today(datetime(2026, 12, 1, 15, 59, tzinfo=timezone.utc)) == "2026-12-01"
    assert checkin.today(datetime(2026, 12, 1, 16, 0, tzinfo=timezone.utc)) == "2026-12-02"
