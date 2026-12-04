"""Every server's game day starts at 4:00 of its own time (module.game_day)."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from module import game_day


def at(hours, minutes=0, *, day=3, hour=12):
    """A moment on this PC, with the PC's clock at UTC+hours:minutes."""
    zone = timezone(timedelta(hours=hours, minutes=minutes))
    return datetime(2026, 12, day, hour, tzinfo=zone)


@pytest.mark.parametrize("region, pc, expected", [
    ("cn", at(8), 4),            # Same zone as the server.
    ("cn", at(-5), 15),          # This PC (UTC-5): 4:00 Beijing is 15:00 the day before.
    ("america", at(-5), 4),
    ("europe", at(-5), 22),
    ("europe", at(1), 4),
    ("asia", at(0), 20),
    ("cn", at(5, 30), 2),        # 1:30 local: the next whole hour, never an earlier one.
])
def test_local_hour_of_each_server(region, pc, expected):
    assert game_day.local_hour(region, pc) == expected


def test_local_reset_and_description():
    reset = game_day.local_reset("cn", at(-5, day=3, hour=12))  # Already Dec 4, 1:00 in Beijing.
    assert reset.strftime("%m-%d %H:%M") == "12-03 15:00"  # Beijing's Dec 4 4:00 is Dec 3 15:00 here.
    assert game_day.describe("cn", at(-5)) == game_day.tr("{server} {hour}:00（本地 {local}）").format(
        server=game_day.tr("国服"), hour=4, local="15:00")


def test_role_regions_from_hoyolab():
    assert game_day.region_of_role("os_usa") == "america"
    assert game_day.region_of_role("os_euro") == "europe"
    assert game_day.region_of_role("os_asia") == "asia"
    assert game_day.region_of_role("os_cht") == "twhkmo"
    assert game_day.region_of_role("prod_cb301_cn") is None   # 国服 roles aren't 国际服 regions.
    assert game_day.region_of_role("") is None


def test_nearest_region_guesses_from_the_pc_clock():
    assert game_day.nearest_region(at(-5)) == "america"
    assert game_day.nearest_region(at(-8)) == "america"
    assert game_day.nearest_region(at(2)) == "europe"
    assert game_day.nearest_region(at(9)) in ("asia", "twhkmo")


def test_resolve_order_hand_picked_then_hoyolab_then_setting_then_clock():
    assert game_day.resolve("cn", "europe", "america") == "cn"  # 国服 has one reset.
    assert game_day.resolve("global", "europe", "america", "asia") == "europe"
    assert game_day.resolve("global", None, "america", "asia") == "america"
    assert game_day.resolve("global", None, None, "asia") == "asia"
    assert game_day.resolve("global", None, None, "auto", at(1)) == "europe"


def passport(server, *roles):
    roles = tuple(SimpleNamespace(game_biz=biz, game_uid=uid, region=region) for biz, uid, region in roles)
    return SimpleNamespace(server=server, roles_for=lambda biz: tuple(r for r in roles if r.game_biz == biz))


def test_detected_region_reads_the_accounts_hoyolab_role():
    passports = (passport("cn", ("abc_cn", "100", "prod_cb301_cn")),
                 passport("global", ("abc_global", "700", "os_usa"), ("abc_global", "800", "os_euro")))
    assert game_day.detected_region("700", passports) == "america"
    assert game_day.detected_region("800", passports) == "europe"
    assert game_day.detected_region("100", passports) is None
    assert game_day.detected_region(None, passports) is None  # Two regions: nothing to say.
    assert game_day.detected_region(None, passports[:1] + (passport("global", ("abc_global", "9", "os_asia")),)) == "asia"


def test_account_region_and_hour_of():
    passports = (passport("global", ("abc_global", "700", "os_euro")),)
    shared = {"game_region": "asia"}
    assert game_day.account_region({"uid": "1", "server": "cn"}, shared, passports) == "cn"
    assert game_day.account_region({"uid": "700", "server": "global", "region": None}, shared, passports) == "europe"
    assert game_day.account_region({"uid": "700", "server": "global", "region": "america"}, shared, passports) == "america"
    assert game_day.account_region({"uid": "5", "server": "global", "region": None}, shared, passports) == "asia"

    assert game_day.hour_of(SimpleNamespace(refresh_hour=7)) == 7
    assert game_day.hour_of(SimpleNamespace()) == 4
    assert game_day.hour_of(None) == 4


def test_a_damaged_passports_file_never_stops_the_day(monkeypatch):
    from module.hoyo import store

    class Broken:
        def __init__(self, *a, **k):
            raise OSError("damaged")
    monkeypatch.setattr(store, "PassportStore", Broken)
    assert game_day._passports() == ()
