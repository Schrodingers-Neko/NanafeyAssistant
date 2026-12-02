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
    assert row.checkinLabel.text() == "今天还没签到" and not row.checkinButton.isHidden()
    done = []
    model.checkedIn.connect(done.append)
    row.checkinButton.click()
    qtbot.waitUntil(lambda: bool(done), timeout=5000)
    assert {r.game: r.state for r in done[0]["cn_10001"]} == {"hk4e_cn": "signed", "hkrpg_cn": "already"}
    qtbot.waitUntil(lambda: "今日已签到 2/2" in section.rows[0].checkinLabel.text(), timeout=2000)
    assert "原神" in section.rows[0].checkinLabel.toolTip()
    assert model.check_in(auto=True) is False               # Done for today: the automatic run leaves it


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


def test_the_settings_dialog_saves_the_games_and_the_switches(qtbot, passports, parent):
    from app.accounts.checkin_dialog import CheckinDialog
    model = PassportModel(store=passports, send=Site([GI, SR, HNA]))
    config = Config()
    dialog = CheckinDialog(model, passports.get("cn_10001"), parent, config=config)
    assert set(dialog.boxes) == {"hk4e_cn", "hkrpg_cn"}     # Nexus Anima has no check-in yet
    assert all(box.isChecked() for box in dialog.boxes.values()) and dialog.chosen() is None
    dialog.boxes["hkrpg_cn"].setChecked(False)
    dialog.autoBox.setChecked(False)
    assert dialog.validate()
    assert passports.get("cn_10001").checkin == ("hk4e_cn",)
    assert config.values == {"daily_checkin_auto": False, "daily_checkin_in_run": True}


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
