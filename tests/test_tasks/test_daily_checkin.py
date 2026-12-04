"""tasks.hoyo.checkin: the daily_checkin task over every saved sign-in, against a fake site."""
import pytest

from module.hoyo import checkin, store
from module.hoyo.client import Profile, Role, Tokens
from tasks.hoyo import checkin as task
from tests.test_module.test_hoyo_checkin import GI, SR, Site

BH3 = Role("bh3_cn", "pc01", "100000003", "舰长", 88)


@pytest.fixture
def passports(tmp_path):
    return store.PassportStore(tmp_path, protect=lambda d: d[::-1], unprotect=lambda d: d[::-1])


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    sent = []
    monkeypatch.setattr(checkin.time, "sleep", lambda s: None)
    from module.notification import notif
    monkeypatch.setattr(notif, "notify", lambda **kw: sent.append(kw))
    return sent


def save(passports, stuid, *roles, status="ok"):
    passports.save("cn", Tokens(stuid, "mid", "st", "ct", "lt", v2=True), Profile(stuid, f"用户{stuid}", ""), roles)
    if status == "expired":
        passports.mark_expired(f"cn_{stuid}")


def test_every_sign_in_is_checked_in_recorded_and_summed_up(passports, quiet):
    save(passports, "10001", GI, SR)
    save(passports, "10002", BH3)
    save(passports, "10003", GI, status="expired")          # Can't check in: reported, not tried
    first = Site([GI, SR], sign_answers={"hkrpg_cn": {"retcode": -1, "message": "活动太火爆了"}})
    second = Site([BH3])

    def site(method, url, headers, params=None, body=None):   # Each sign-in sees its own characters
        target = second if "account_id_v2=10002" in headers.get("Cookie", "") else first
        return target(method, url, headers, params, body)
    results = task.run_checkins(store=passports, send=site)
    assert set(results) == {"cn_10001", "cn_10002", "cn_10003"}
    assert [r.state for r in results["cn_10001"]] == ["signed", "failed"]
    assert [(r.game, r.state) for r in results["cn_10003"]] == [("", "expired")]
    journal = checkin.journal(passports)
    assert journal.results("cn_10001")[0].state == "signed" and not journal.done_today("cn_10001")
    assert journal.results("cn_10003") is None              # Checks in as soon as it's signed in again
    assert len(quiet) == 1 and "完成 2/4" in quiet[0]["content"] and "活动太火爆了" in quiet[0]["content"]
    assert "用户10003 · 登录已失效" in quiet[0]["content"]
    assert "100000002" not in quiet[0]["content"]           # UIDs masked in what goes out


def test_a_lapsed_sign_in_alone_still_sends_a_notification(passports, quiet):
    save(passports, "10003", GI, status="expired")
    site = Site([GI])
    results = task.run_checkins(store=passports, send=site, skip_done=True)
    assert list(results) == ["cn_10003"] and not site.calls
    assert len(quiet) == 1 and "登录已失效" in quiet[0]["content"]


def test_the_automatic_run_skips_what_is_done_today(passports, quiet):
    save(passports, "10001", GI)
    checkin.journal(passports).record("cn_10001", [checkin.Result("hk4e_cn", "1", "cn_gf01", "signed")])
    site = Site([GI])
    assert task.run_checkins(store=passports, send=site, skip_done=True) == {} and not site.calls and not quiet


def test_the_task_reports_failure_only_for_unfinished_games(passports, monkeypatch):
    monkeypatch.setattr(task, "PassportStore", lambda: passports)
    assert task.daily_checkin() is True                     # Nothing to do is fine
    save(passports, "10001", GI)
    monkeypatch.setattr(checkin, "default_send", Site([GI], sign_answers={
        "hk4e_cn": {"retcode": 0, "data": {"risk_code": 375, "gt": "g", "success": 1}}}))
    monkeypatch.setattr(task.checkin, "check_in", lambda store, pid, log=None, **kw: checkin.check_in(
        store, pid, send=checkin.default_send, sleep=lambda s: None))
    assert task.daily_checkin() is False


def test_a_full_run_checks_in_first_but_never_fails_over_it(monkeypatch):
    calls = []

    class Config:
        def __init__(self, on):
            self.on = on

        def get_value(self, key, default=None):
            return self.on if key == task.IN_RUN else default
    from module.hna import content
    monkeypatch.setattr(content, "NETWORK_ENABLED", True)
    monkeypatch.setattr(task, "run_checkins", lambda **kw: calls.append(kw))
    task.checkin_before_run(Config(False))
    assert calls == []
    task.checkin_before_run(Config(True))
    assert calls == [{"skip_done": True}]

    def broken(**kw):
        raise RuntimeError("boom")
    monkeypatch.setattr(task, "run_checkins", broken)
    task.checkin_before_run(Config(True))                   # Logged, not raised


def test_results_read_as_plain_lines():
    line = task.describe(checkin.Result("hk4e_cn", "123456789", "cn_gf01", "signed", 5, "原石 ×60"))
    assert line.startswith("原神（12****89）") and "累计签到 5 天" in line and "原石 ×60" in line
    assert "HoYoLAB" in task.describe(checkin.Result("hk4e_global", "8", "os_asia", "already"))
    assert "网络错误" in task.describe(checkin.Result("", "", "", "failed", message="网络错误"))
    assert task.describe(checkin.Result("", "", "", "expired")) == "登录已失效，请重新登录"
