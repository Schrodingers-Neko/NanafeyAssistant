"""Daily check-in on the Accounts page: the sign-in row's line and button, the settings dialog, and the
model's manual and automatic runs. A fake site only; nothing reaches the network."""
import pytest
from PySide6.QtWidgets import QWidget

from app.accounts.passport_card import PassportSection, checkin_text
from app.content import passport_model
from app.content.passport_model import PassportModel
from module.hoyo import checkin, store
from module.hoyo.client import Profile, Tokens
from tests.test_module.test_hoyo_checkin import GI, HNA, SR, Site


@pytest.fixture
def passports(tmp_path):
    passports = store.PassportStore(tmp_path, protect=lambda d: d[::-1], unprotect=lambda d: d[::-1])
    passports.save("cn", Tokens("10001", "mid", "st", "ct", "lt", v2=True), Profile("10001", "测试", ""),
                   (GI, SR, HNA))
    return passports


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(checkin.time, "sleep", lambda s: None)
    from module.notification import notif
    monkeypatch.setattr(notif, "notify", lambda **kw: None)


@pytest.fixture
def parent(qtbot):
    widget = QWidget()
    widget.resize(900, 700)
    qtbot.addWidget(widget)
    return widget


class Config:
    def __init__(self, **values):
        self.values = values

    def get_value(self, key, default=None):
        return self.values.get(key, default)

    def set_value(self, key, value):
        self.values[key] = value


def test_check_in_now_from_the_row_and_see_todays_result(qtbot, passports, parent):
    site = Site([GI, SR, HNA], signed={"hkrpg_cn"})
    model = PassportModel(store=passports, send=site)
    section = PassportSection(model, parent)
    row = section.rows[0]
    assert row.checkinLabel.text() == "今日未签到" and not row.checkinButton.isHidden()
    done = []
    model.checkedIn.connect(done.append)
    row.checkinButton.click()
    qtbot.waitUntil(lambda: bool(done), timeout=5000)
    assert {r.game: r.state for r in done[0]["cn_10001"]} == {"hk4e_cn": "signed", "hkrpg_cn": "already"}
    qtbot.waitUntil(lambda: "今日已签到 2/2" in section.rows[0].checkinLabel.text(), timeout=2000)
    assert "原神" in section.rows[0].checkinLabel.toolTip()
    assert model.check_in(auto=True) is False               # Done for today: the automatic run leaves it


def test_a_row_click_runs_after_the_row_returns_so_a_re_render_cant_pull_it_away(qtbot, passports, parent,
                                                                                monkeypatch):
    """每日签到设置 opened from the row's menu, then saved (which re-renders the rows): the dialog opens only
    after the row's click has returned, and the old row is gone without taking the program with it."""
    model = PassportModel(store=passports, send=Site([GI, SR, HNA]))
    section = PassportSection(model, parent)
    monkeypatch.setattr(PassportSection, "_nonBlocking", True)
    opened = []
    real = PassportSection.openCheckinSettings
    monkeypatch.setattr(PassportSection, "openCheckinSettings", lambda self, pid: opened.append(real(self, pid)))
    section.render()   # Connect again, to the patched method
    row = section.rows[0]
    row.checkinSettingsClicked.emit("cn_10001")
    assert opened == []    # Not inside the row's own click
    qtbot.waitUntil(lambda: bool(opened), timeout=2000)
    dialog = opened[0]
    dialog.boxes[checkin.role_key(SR)].setChecked(False)
    dialog.config = type("C", (), {"get_value": lambda *a: True, "set_value": lambda *a: None})()
    assert dialog.validate()
    qtbot.waitUntil(lambda: section.rows and section.rows[0] is not row, timeout=2000)
    assert passports.get("cn_10001").checkin == ("hk4e_cn",)
    dialog.reject()


def test_the_auto_check_in_switch_sits_beside_the_heading(qtbot, passports, parent):
    config = Config(daily_checkin_auto=False)
    section = PassportSection(PassportModel(store=passports, send=Site([GI, SR, HNA])), parent, config=config)
    assert not section.autoSwitch.isHidden() and not section.autoSwitch.isChecked()
    section.autoSwitch.setChecked(True)
    assert config.values["daily_checkin_auto"] is True
    row = section.rows[0]
    assert not row.settingsButton.isHidden() and row.signInButton.isHidden()


def test_an_expired_card_offers_only_signing_in_again(qtbot, passports, parent):
    passports.mark_expired("cn_10001")
    section = PassportSection(PassportModel(store=passports, send=Site([GI, SR, HNA])), parent, config=Config())
    row = section.rows[0]
    assert row.expired and not row.signInButton.isHidden()
    assert row.checkinButton.isHidden() and row.settingsButton.isHidden() and row.refreshButton.isHidden()
    assert section.autoSwitch.isHidden()      # Nothing left that can check in


def test_a_problem_shows_on_the_row(qtbot, passports, parent):
    model = PassportModel(store=passports, send=Site([GI, SR, HNA]))
    checkin.journal(passports).record("cn_10001", [
        checkin.Result("hk4e_cn", "100000001", "cn_gf01", "signed", 3),
        checkin.Result("hkrpg_cn", "100000002", "prod_gf_cn", "captcha")])
    text, bad = checkin_text(model, passports.get("cn_10001"))
    assert bad and "1/2" in text and "人机验证" in text
    passports.set_checkin("cn_10001", [])
    model.reload()
    assert checkin_text(model, passports.get("cn_10001")) == ("", False)    # Nothing chosen: no line


def test_the_settings_dialog_saves_the_games_and_the_full_run_switch(qtbot, passports, parent):
    from app.accounts.checkin_dialog import CheckinDialog
    model = PassportModel(store=passports, send=Site([GI, SR, HNA]))
    config = Config()
    dialog = CheckinDialog(model, passports.get("cn_10001"), parent, config=config)
    gi, sr = checkin.role_key(GI), checkin.role_key(SR)
    assert set(dialog.boxes) == {gi, sr}     # Nexus Anima has no check-in yet
    assert all(box.isChecked() for box in dialog.boxes.values()) and dialog.chosen() is None
    assert "旅行者" in dialog.boxes[gi].text() and "100000001" not in dialog.boxes[gi].text()  # UID masked
    dialog.boxes[sr].setChecked(False)
    dialog.runBox.setChecked(False)
    assert not hasattr(dialog, "autoBox")      # 每天自动签到 is on the page, beside the section's heading
    assert dialog.validate()
    assert passports.get("cn_10001").checkin == ("hk4e_cn",)
    assert config.values == {"daily_checkin_in_run": False}


def test_characters_of_one_game_are_picked_one_by_one(qtbot, passports, parent):
    """Three Honkai Impact 3rd characters: untick one, and only the other two are saved; a game saved
    whole (the old choice) still ticks all of its characters."""
    from app.accounts.checkin_dialog import CheckinDialog
    from module.hoyo.client import Role
    bh3 = [Role("bh3_cn", region, uid, "舰长", 88) for region, uid in
           (("pc01", "100000011"), ("android01", "100000012"), ("hun01", "100000013"))]
    passports.save("cn", Tokens("10001", "mid", "st", "ct", "lt", v2=True), Profile("10001", "测试", ""),
                   (GI, *bh3))
    passports.set_checkin("cn_10001", ["bh3_cn"])   # Saved by game, as before
    model = PassportModel(store=passports, send=Site([GI]))
    dialog = CheckinDialog(model, passports.get("cn_10001"), parent, config=Config())
    keys = [checkin.role_key(role) for role in bh3]
    assert all(dialog.boxes[key].isChecked() for key in keys) and not dialog.boxes[checkin.role_key(GI)].isChecked()
    dialog.boxes[keys[1]].setChecked(False)
    assert dialog.validate()
    passport = passports.get("cn_10001")
    assert passport.checkin == (keys[0], keys[2])
    assert [role.game_uid for role in checkin.chosen_roles(passport)] == ["100000011", "100000013"]
    dialog = CheckinDialog(model, passport, parent, config=Config())
    assert [dialog.boxes[key].isChecked() for key in keys] == [True, False, True]
    dialog.boxes[keys[1]].setChecked(True)   # The whole game again: saved as the game
    assert dialog.chosen() == ["bh3_cn"]


def test_the_automatic_run_follows_its_switch(qtbot, passports, monkeypatch):
    model = PassportModel(store=passports, send=Site([GI, SR, HNA]))
    started = []
    monkeypatch.setattr(model, "check_in", lambda **kw: started.append(kw) or True)
    monkeypatch.setattr(passport_model, "network_enabled", lambda: True)
    from module.config import cfg
    monkeypatch.setattr(cfg, "get_value", lambda key, default=None: False if key == "daily_checkin_auto" else default)
    model.autoCheckIn()
    assert started == []
    monkeypatch.setattr(cfg, "get_value", lambda key, default=None: True if key == "daily_checkin_auto" else default)
    model.autoCheckIn()
    assert started == [{"auto": True}]


def test_signing_out_forgets_todays_results(qtbot, passports):
    model = PassportModel(store=passports, send=Site([GI]))
    checkin.journal(passports).record("cn_10001", [checkin.Result("hk4e_cn", "1", "cn_gf01", "signed")])
    model.sign_out("cn_10001")
    assert checkin.journal(passports).results("cn_10001") is None


def test_a_lapsed_sign_in_is_reported_by_the_automatic_run_once_a_day(qtbot, passports, monkeypatch):
    from module.notification import notif
    sent = []
    monkeypatch.setattr(notif, "notify", lambda **kw: sent.append(kw))
    passports.mark_expired("cn_10001")
    model = PassportModel(store=passports, send=Site([GI, SR, HNA]))
    told = []
    model.signedOut.connect(told.append)
    done = []
    model.checkedIn.connect(done.append)
    assert model.check_in(auto=True) is True
    qtbot.waitUntil(lambda: bool(done), timeout=5000)
    assert len(sent) == 1 and "登录已失效" in sent[0]["content"]
    assert told == []                   # Already said when the lapse was found: no second tray message
    assert model.check_in(auto=True) is False               # Once a day
    assert model.check_in("cn_10001") is False              # A press of the button can't check it in either
    monkeypatch.setattr(checkin, "today", lambda now=None: "2099-01-01")
    assert model.check_in(auto=True) is True                # The next day, again


def test_the_avatar_mark_says_when_the_check_in_needs_the_user(qtbot, passports):
    model = PassportModel(store=passports, send=Site([GI]))
    assert model.attention() is None                        # Not run yet today: nothing to do for the user
    journal = checkin.journal(passports)
    journal.record("cn_10001", [checkin.Result("hk4e_cn", "1", "cn_gf01", "signed")])
    assert model.attention() is None
    journal.record("cn_10001", [checkin.Result("hk4e_cn", "1", "cn_gf01", "captcha")])
    kind, text = model.attention()
    assert kind == "error" and "未全部完成" in text
    passports.mark_expired("cn_10001")
    model.reload()
    kind, text = model.attention()
    assert kind == "warning" and "登录已失效" in text
    passports.set_checkin("cn_10001", [])                   # Nothing to check in: still lapsed, said plainly
    model.reload()
    kind, text = model.attention()
    assert kind == "warning" and "登录已失效" in text and "签到" not in text
