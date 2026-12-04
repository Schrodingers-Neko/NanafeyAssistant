"""When the game's day starts: 4:00 server time, on every server.

Daily and weekly progress (plans, overview, account rotation) is counted in game days. Each server resets
at 4:00 of its own time zone, so the reset is worked out from the account's server, not picked by hand:

* 国服 (cn): UTC+8.
* 国际服 (global) has regions: Asia and TW/HK/MO (UTC+8), America (UTC-5) and Europe (UTC+1). The region
  is read from the account's Nexus Anima role on its linked Miyoushe / HoYoLAB sign-in when there is one,
  else the user's choice, else the region nearest this PC's time zone.

Server times are fixed offsets (no daylight saving); this PC's own clock may shift, so the local hour is
computed for the current date. The rest of the code compares local times against a whole hour: when the
local reset falls between hours (a UTC+5:30 PC, say), the next whole hour is used, never an earlier one.
Check-ins have their own day (Beijing midnight, module.hoyo.checkin).
"""
from datetime import datetime, timedelta, timezone

from module.localization import tr

RESET_HOUR = 4
OFFSETS = {"cn": 8, "america": -5, "europe": 1, "asia": 8, "twhkmo": 8}
GLOBAL_REGIONS = ("america", "europe", "asia", "twhkmo")
AUTO = "auto"
SETTING = "game_region"  # 国际服 region when no account says otherwise: "auto" or one of GLOBAL_REGIONS

# Role regions as Miyoushe / HoYoLAB name them (os_usa, os_euro, os_asia, os_cht for HoYoverse's games).
_ROLE_HINTS = (("usa", "america"), ("america", "america"), ("euro", "europe"), ("asia", "asia"),
               ("cht", "twhkmo"), ("tw", "twhkmo"))


def region_names():
    # Built on each call so the text follows the current language.
    return {"cn": tr("国服"), "america": tr("美服"), "europe": tr("欧服"), "asia": tr("亚服"),
            "twhkmo": tr("港澳台服")}


def region_of_role(region) -> str | None:
    """The 国际服 region of a HoYoLAB role region ("os_usa" → "america"), or None if it isn't one."""
    text = str(region or "").lower()
    if not text.startswith("os"):
        return None
    return next((name for hint, name in _ROLE_HINTS if hint in text), None)


def _local(now):
    if now is None:
        return datetime.now().astimezone()
    return now if now.tzinfo is not None else now.astimezone()


def local_reset(region, now=None) -> datetime:
    """The reset of `region` on that server's current calendar date, in this PC's time zone (it may still be
    ahead: between the server's midnight and 4:00). Callers use its time of day."""
    now = _local(now)
    server = timezone(timedelta(hours=OFFSETS.get(region, OFFSETS["cn"])))
    day = now.astimezone(server).date()
    return datetime(day.year, day.month, day.day, RESET_HOUR, tzinfo=server).astimezone(now.tzinfo)


def local_hour(region, now=None) -> int:
    """The local whole hour the game day of `region` starts at (rounded up when it falls between hours)."""
    reset = local_reset(region, now)
    return (reset.hour + (1 if reset.minute or reset.second else 0)) % 24


def nearest_region(now=None) -> str:
    """The 国际服 region whose time zone is nearest this PC's (the guess when nothing else says)."""
    offset = _local(now).utcoffset().total_seconds() / 3600

    def distance(region):
        gap = abs(OFFSETS[region] - offset) % 24
        return min(gap, 24 - gap)
    return min(GLOBAL_REGIONS, key=distance)


def resolve(server, chosen=None, detected=None, fallback=None, now=None) -> str:
    """The region whose reset counts: 国服 is one; on 国际服 a hand-picked region, then the one read from
    Miyoushe / HoYoLAB, then the global setting, then the nearest to this PC."""
    if server != "global":
        return "cn"
    for region in (chosen, detected, fallback):
        if region in GLOBAL_REGIONS:
            return region
    return nearest_region(now)


def describe(region, now=None) -> str:
    """"国服 4:00（本地 15:00）" for the settings that show it."""
    reset = local_reset(region, now)
    return tr("{server} {hour}:00（本地 {local}）").format(
        server=region_names().get(region, region), hour=RESET_HOUR, local=reset.strftime("%H:%M"))


# Where the region comes from -------------------------------------------------------------------------

_cache = {}


def _passports():
    """The saved sign-ins (their cached roles), read again only when the file changes."""
    try:
        from module.hoyo.store import PassportStore
        store = PassportStore()
        try:
            stamp = (str(store.index_path), store.index_path.stat().st_mtime_ns)
        except OSError:
            return ()
        if _cache.get("stamp") != stamp:
            _cache.update(stamp=stamp, passports=store.list())
        return _cache["passports"]
    except Exception as error:  # A damaged passports file must not stop anything that counts game days.
        from module.logger import log  # Not at import: module.logger loads the live config.
        log.warning(f"读取米游社 / HoYoLAB 登录信息失败：{error}")
        return ()


def detected_region(uid=None, passports=None) -> str | None:
    """The 国际服 region of this game account's Nexus Anima role on a HoYoLAB sign-in. Without a UID,
    the region of the only one there is (several different ones say nothing)."""
    passports = _passports() if passports is None else passports
    found = set()
    for passport in passports:
        if getattr(passport, "server", "") != "global":
            continue
        for role in passport.roles_for("abc_global"):
            if uid is None or role.game_uid == str(uid):
                region = region_of_role(role.region)
                if region is not None:
                    found.add(region)
    return found.pop() if len(found) == 1 else None


def setting(config) -> str:
    """The 国际服 region setting (global, never per account): a region or "auto". `config` may also be
    the plain dict of shared values."""
    if isinstance(config, dict):
        value = config.get(SETTING, AUTO)
    elif hasattr(config, "shared_value"):
        value = config.shared_value(SETTING, AUTO)
    else:
        value = config.get_value(SETTING, AUTO)
    return value if value in GLOBAL_REGIONS else AUTO


def account_region(row, config, passports=None, now=None) -> str:
    """The region whose reset counts for a saved game account (a row of module.accounts.store)."""
    server = row.get("server", "cn")
    if server != "global":
        return "cn"
    chosen = row.get("region")
    detected = None if chosen in GLOBAL_REGIONS else detected_region(row.get("uid"), passports)
    return resolve(server, chosen, detected, setting(config), now)


def config_region(config, passports=None, now=None) -> str:
    """The region whose reset counts when no account is bound: the game server setting (or the selected
    client's server), and on 国际服 the region setting or the only HoYoLAB role there is."""
    try:
        from module.hna import servers
        server = servers.resolve(config).id
    except Exception as error:
        from module.logger import log
        log.warning(f"判断游戏服务器失败：{error}")
        server = "cn"
    if server != "global":
        return "cn"
    chosen = setting(config)
    detected = None if chosen in GLOBAL_REGIONS else detected_region(None, passports)
    return resolve(server, chosen, detected, None, now)


def hour_of(config) -> int:
    """`config.refresh_hour` (module.config works it out from the server), or 4 when `config` can't say."""
    try:
        value = config.refresh_hour
    except Exception:
        return RESET_HOUR
    return value if type(value) is int and 0 <= value < 24 else RESET_HOUR
