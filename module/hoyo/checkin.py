"""Daily sign-in rewards (签到福利) for every game on a Miyoushe / HoYoLAB sign-in (PLAN.md, M5 step 4). No Qt.

Each game's check-in is an event page (`event/luna` on Miyoushe, `event/sol` / `luna/os` / `mani` on
HoYoLAB) with three calls: `info` (signed today? days this month), `sign`, `home` (this month's rewards).
They take the sign-in's web cookies, so `check_in` first brings the sign-in up to date through
module.hoyo.session (new cookies from the stoken when they lapsed; `SignedOut` when even that's refused).

Several games at once, like Fufu: every character on the sign-in whose game has a check-in, or only the
games and characters the user picked (`Passport.checkin`). Nexus Anima joins when its check-in event exists (official
release); 星布谷地 (Petit Planet) joined when its event opened (2026-12-04). One game's failure never stops the others: every character ends as a `Result`, and nothing here
raises past `check_in`. A captcha can't be solved without the user, so it's reported, not retried.

Spike S9 (2026-12-02, read-only, the user's Miyoushe sign-in): `info` and `home` answered for 崩坏3 (three
servers), 原神, 星穹铁道 and 绝区零 with the saved web cookies. `sign` itself and HoYoLAB weren't tried
there (HoYoLAB needs an account the user doesn't have): Genshin's HoYoLAB endpoint is Fufu's, the other
HoYoLAB games' come from genshin.py (MIT).

Ported in part from FufuLauncher (MIT): `Services/Checkin/MiyousheGameCheckinService.cs`,
`MiyousheRequestPacer.cs`, `HoyolabCheckinService.cs`, `Models/Checkin/MiyousheCheckinGame.cs`.
Portions ported from FufuLauncher, Copyright (c) 2025 Dev. CodeCubist, licensed under the MIT License.
"""
from __future__ import annotations

import hashlib
import json
import random
import string
import time
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import session
from .client import HoyoError, Tokens, _json, default_send

SALT_SIGN = "G1ktdwFL4IyGkHuuWSmz0wUe9Db9scyK"     # Miyoushe web pages (Fufu's Tools.GetDs(web: true))
BBS_VERSION = "2.93.1"
CN_AGENT = ("Mozilla/5.0 (Linux; Android 12; Unspecified Device) AppleWebKit/537.36 (KHTML, like Gecko) "
            f"Version/4.0 Chrome/103.0.5060.129 Mobile Safari/537.36 miHoYoBBS/{BBS_VERSION}")
OS_AGENT = ("Mozilla/5.0 (Linux; Android 13; Pixel 5) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 "
            "Chrome/118.0.0.0 Mobile Safari/537.36 miHoYoBBSOversea/2.54.0")
ALREADY_SIGNED = (-5003,)
COOKIE_REFUSED = session.COOKIE_REFUSED
RATE_LIMITED = (-500004,)
MAX_WAITS = 2                   # Waits after "too many requests" per call, then the game is reported
MAX_WAIT = 30                   # Longest single wait (seconds)
RESET = timezone(timedelta(hours=8))    # Both sites roll the day over at midnight Beijing time


@dataclass(frozen=True)
class Game:
    key: str                # game_biz
    name: str               # msgid, translated where shown
    server: str             # "cn" or "global"
    act_id: str
    base: str               # The event's API, without /info, /sign, /home
    sign_game: str = ""     # x-rpc-signgame, for the games whose event wants it
    referer: str = "https://act.mihoyo.com/"


# Game names as msgids (translated where shown); tools.i18n reads this table.
GAME_NAMES = {
    "hk4e": "原神",
    "hkrpg": "崩坏：星穹铁道",
    "nap": "绝区零",
    "bh3": "崩坏3",
    "bh2": "崩坏学园2",
    "nxx": "未定事件簿",
    "hyg": "星布谷地",
}
LUNA = "https://api-takumi.mihoyo.com/event/luna"
WEBSTATIC = "https://webstatic.mihoyo.com/bbs/event/signin/{}/index.html?act_id={}"
GAMES = {game.key: game for game in (
    Game("hk4e_cn", GAME_NAMES["hk4e"], "cn", "e202311201442471", LUNA, "hk4e"),
    Game("hkrpg_cn", GAME_NAMES["hkrpg"], "cn", "e202304121516551", LUNA),
    Game("nap_cn", GAME_NAMES["nap"], "cn", "e202406242138391", "https://act-nap-api.mihoyo.com/event/luna/zzz", "zzz"),
    Game("bh3_cn", GAME_NAMES["bh3"], "cn", "e202306201626331", LUNA, referer=WEBSTATIC.format("bh3", "e202306201626331")),
    Game("bh2_cn", GAME_NAMES["bh2"], "cn", "e202203291431091", LUNA, referer=WEBSTATIC.format("bh2", "e202203291431091")),
    Game("nxx_cn", GAME_NAMES["nxx"], "cn", "e202202251749321", LUNA, referer=WEBSTATIC.format("nxx", "e202202251749321")),
    # 星布谷地 (Petit Planet, Miyoushe board 10, server 露卡之心 prod_gf_cn): its 每日签到 opened 2026-12-04, a new
    # page (act.mihoyo.com/planet/community/signin) whose config sends x-rpc-signgame: hyg to luna/<biz>.
    # Plain luna answered the same; info and home checked read-only with the user's sign-in that day.
    Game("hyg_cn", GAME_NAMES["hyg"], "cn", "e202611241658231", LUNA + "/hyg", "hyg"),
    Game("hk4e_global", GAME_NAMES["hk4e"], "global", "e202102251931481", "https://sg-hk4e-api.hoyoverse.com/event/sol",
         referer="https://act.hoyolab.com/"),
    Game("hkrpg_global", GAME_NAMES["hkrpg"], "global", "e202303301540311",
         "https://sg-public-api.hoyolab.com/event/luna/os", referer="https://act.hoyolab.com/"),
    Game("nap_global", GAME_NAMES["nap"], "global", "e202406031448091",
         "https://sg-public-api.hoyolab.com/event/luna/zzz/os", "zzz", referer="https://act.hoyolab.com/"),
    Game("bh3_global", GAME_NAMES["bh3"], "global", "e202110291205111", "https://sg-public-api.hoyolab.com/event/mani",
         referer="https://act.hoyolab.com/"),
    # Petit Planet on HoYoLAB (game_id 10): its Check In tool opened 2026-12-04
    # (act.hoyolab.com/planet/mx-community/signin), whose config sends x-rpc-signgame: hyg to this host.
    # Only `home` was checked (no HoYoLAB sign-in to try `info` with); `info` answers -100 without one.
    Game("hyg_global", GAME_NAMES["hyg"], "global", "e202611201450041",
         "https://sg-act-public-api.hoyolab.com/event/luna/hyg/os", "hyg", referer="https://act.hoyolab.com/"),
)}

# What a Result's state means, as msgids (translate where shown).
STATE_TEXT = {
    "signed": "签到成功",
    "already": "今天已签到",
    "captcha": "触发人机验证，请在米游社 / HoYoLAB 中手动签到",
    "first_bind": "请先在米游社 / HoYoLAB 中打开一次该游戏的签到页",
    "expired": "登录已失效，请重新登录",
    "failed": "签到失败",
}
# The same, in a few words, for places with little room (the Accounts page's sign-in row).
SHORT_TEXT = {
    "captcha": "需要人机验证",
    "first_bind": "需要先打开签到页",
    "expired": "登录已失效",
    "failed": "签到失败",
}
OK_STATES = ("signed", "already")


@dataclass(frozen=True)
class Result:
    game: str               # game_biz ("" for a problem with the sign-in itself)
    uid: str
    region: str
    state: str              # A key of STATE_TEXT
    days: int = 0           # Days signed this month, after today's
    reward: str = ""        # Today's reward, "名称 ×数量"
    message: str = ""       # The site's own message when it failed

    @property
    def ok(self):
        return self.state in OK_STATES


def today(now=None) -> str:
    """The check-in day (Beijing time), as YYYY-MM-DD."""
    return (now or datetime.now(RESET)).astimezone(RESET).date().isoformat()


def supported(server, game_biz) -> bool:
    game = GAMES.get(game_biz)
    return game is not None and game.server == server


def checkable_roles(passport):
    """The sign-in's characters that have a check-in, one per (game, server, UID)."""
    seen, roles = set(), []
    for role in passport.roles:
        key = (role.game_biz, role.region, role.game_uid)
        if supported(passport.server, role.game_biz) and role.game_uid and role.region and key not in seen:
            seen.add(key)
            roles.append(role)
    return roles


def role_key(role):
    """One character in `Passport.checkin`. A bare game_biz there means every character of that game,
    including ones found later."""
    return f"{role.game_biz}:{role.region}:{role.game_uid}"


def chosen_roles(passport):
    """The characters to check in: all of them unless the user picked games or characters
    (`Passport.checkin`)."""
    picked = getattr(passport, "checkin", None)
    roles = checkable_roles(passport)
    if picked is None:
        return roles
    picked = set(picked)
    return [role for role in roles if role.game_biz in picked or role_key(role) in picked]


# ── Requests ──────────────────────────────────────────────────────────────────────────────────────

def _ds():
    t = str(int(time.time()))
    r = "".join(random.choices(string.ascii_letters + string.digits, k=6))
    return f"{t},{r},{hashlib.md5(f'salt={SALT_SIGN}&t={t}&r={r}'.encode()).hexdigest()}"


def _device_id(device):
    return hashlib.md5(("nanafey-checkin:" + device.device_id).encode()).hexdigest()


def _headers(game: Game, device, tokens: Tokens):
    if game.server == "global":
        headers = {"Accept": "application/json, text/plain, */*", "Origin": "https://act.hoyolab.com",
                   "Referer": game.referer, "x-rpc-app_version": "2.54.0", "x-rpc-client_type": "5",
                   "x-rpc-language": "zh-cn", "x-rpc-game_biz": game.key, "X-Requested-With": "com.mihoyo.hoyolab",
                   "User-Agent": OS_AGENT}
    else:
        origin = "https://webstatic.mihoyo.com" if game.referer.startswith("https://webstatic.") \
            else "https://act.mihoyo.com"
        headers = {"DS": _ds(), "x-rpc-client_type": "5", "x-rpc-app_version": BBS_VERSION,
                   "x-rpc-channel": "miyousheluodi", "X-Requested-With": "com.mihoyo.hyperion",
                   "Referer": game.referer, "Origin": origin, "User-Agent": CN_AGENT}
    headers.update({"Cookie": tokens.web_cookie(), "x-rpc-device_id": _device_id(device)})
    if game.sign_game:
        headers["x-rpc-signgame"] = game.sign_game
    return headers


class _Pacer:
    """Fufu's pacing: half a second to a second between requests, a few seconds between characters,
    and short waits (at most MAX_WAITS, each at most MAX_WAIT) when the site says "too many requests"."""

    def __init__(self, sleep, rand):
        self.sleep, self.rand = sleep, rand
        self.calls = 0

    def before_call(self):
        if self.calls:
            self.sleep(self.rand(0.5, 1.0))
        self.calls += 1

    def between_roles(self):
        self.sleep(self.rand(2.0, 5.0))

    def backoff(self, attempt):
        self.sleep(min(MAX_WAIT, 2 ** (attempt + 1) + self.rand(0, 0.5)))


class _Failed(Exception):
    def __init__(self, state, message="", code=None):
        super().__init__(message)
        self.state, self.message, self.code = state, message, code


def _request(send, pacer, method, url, headers, *, params=None, body=None):
    """The answer's (retcode, message, data). Network errors and refusals become _Failed."""
    if body is not None:
        headers = {**headers, "Content-Type": "application/json"}
    for attempt in range(MAX_WAITS + 1):
        pacer.before_call()
        try:
            answer = send(method, url, headers, params, body)
        except Exception as error:  # The HTTP library's error; our headers aren't in it.
            raise _Failed("failed", f"网络错误（{type(error).__name__}）") from None
        status, payload = answer[0], answer[1]
        code = payload.get("retcode") if isinstance(payload, dict) else None
        limited = status == 429 or code in RATE_LIMITED
        if limited and attempt < MAX_WAITS:
            pacer.backoff(attempt)
            continue
        if limited:
            raise _Failed("failed", "请求过于频繁，请稍后再试", code)
        if status != 200 or not isinstance(payload, dict):
            raise _Failed("failed", f"HTTP {status}")
        data = payload.get("data")
        return code, str(payload.get("message") or ""), data if isinstance(data, dict) else {}
    raise _Failed("failed")  # Not reached


def _ok(answer, what):
    code, message, data = answer
    if code in COOKIE_REFUSED:
        raise _Failed("expired", message, code)
    if code != 0:
        raise _Failed("failed", f"{what}：{message or '未知错误'}（{code}）", code)
    return data


def _needs_captcha(data):
    """A sign answer that "succeeded" but asks for a captcha first (Miyoushe: success / is_risk /
    risk_code; HoYoLAB: the same inside gt_result)."""
    for part in (data, data.get("gt_result") if isinstance(data.get("gt_result"), dict) else {}):
        if part.get("is_risk") or part.get("gt") or (part.get("success") not in (None, 0)) or \
                part.get("risk_code") not in (None, 0):
            return True
    return False


def _reward(home, days):
    awards = home.get("awards") if isinstance(home.get("awards"), list) else []
    if 0 < days <= len(awards) and isinstance(awards[days - 1], dict):
        award = awards[days - 1]
        return f"{award.get('name') or ''} ×{award.get('cnt') or 0}".strip()
    return ""


def check_in_role(device, tokens, role, *, send=default_send, pacer=None) -> Result:
    """Check one character in. Never raises."""
    game = GAMES[role.game_biz]
    pacer = pacer or _Pacer(lambda seconds: time.sleep(seconds), random.uniform)
    params = {"lang": "zh-cn", "act_id": game.act_id, "region": role.region, "uid": role.game_uid}
    result = Result(game.key, role.game_uid, role.region, "failed")
    try:
        info = _ok(_request(send, pacer, "GET", game.base + "/info", _headers(game, device, tokens),
                            params=params), "读取签到状态")
        if info.get("first_bind"):
            return replace(result, state="first_bind")
        already = bool(info.get("is_sign"))
        if not already:
            body = _json({"act_id": game.act_id, "region": role.region, "uid": role.game_uid})
            code, message, data = _request(send, pacer, "POST", game.base + "/sign", _headers(game, device, tokens),
                                           params={"lang": "zh-cn"} if game.server == "global" else None, body=body)
            if code in ALREADY_SIGNED:
                already = True
            else:
                data = _ok((code, message, data), "签到")
                if _needs_captcha(data):
                    return replace(result, state="captcha")
            info = _ok(_request(send, pacer, "GET", game.base + "/info", _headers(game, device, tokens),
                                params=params), "读取签到状态")
            if not info.get("is_sign"):
                return replace(result, state="failed", message="签到后仍显示未签到")
        days = int(info.get("total_sign_day") or 0)
        reward = ""
        try:
            home = _ok(_request(send, pacer, "GET", game.base + "/home", _headers(game, device, tokens),
                                params={"lang": "zh-cn", "act_id": game.act_id}), "读取签到奖励")
            reward = _reward(home, days)
        except _Failed:
            pass  # The reward's name is a nicety; the check-in itself is done.
        return replace(result, state="already" if already else "signed", days=days, reward=reward)
    except _Failed as failed:
        return replace(result, state=failed.state, message=failed.message)
    except Exception as error:  # Never let one game stop the others.
        return replace(result, state="failed", message=type(error).__name__)


def check_in(store, pid, *, games=None, send=default_send, sleep=None, rand=None, log=None) -> list[Result]:
    """Check in every chosen character on one sign-in. `games` overrides the sign-in's own choice.
    Never raises: a sign-in that can't be used ends as one Result with game ""."""
    try:
        passport = session.refresh(store, pid, send=send, log=log)
    except session.SignedOut as error:
        store.mark_expired(pid)
        return [Result("", "", "", "expired", message=str(error))]
    except HoyoError as error:
        passport = store.get(pid)
        if passport is None or error.code in COOKIE_REFUSED or store.tokens(pid) is None:
            return [Result("", "", "", "failed", message=str(error))]
        if log is not None:  # Network trouble loading the profile: the saved cookies may still sign.
            log.warning(f"米游社 / HoYoLAB 资料没能更新，用已保存的凭据继续签到：{error}")
    except Exception as error:
        return [Result("", "", "", "failed", message=type(error).__name__)]
    tokens, device = store.tokens(pid), store.device()
    roles = chosen_roles(passport)
    if games is not None:
        roles = [role for role in checkable_roles(passport) if role.game_biz in games]
    pacer = _Pacer(sleep or time.sleep, rand or random.uniform)
    results = []
    for index, role in enumerate(roles):
        if index:
            pacer.between_roles()
        results.append(check_in_role(device, tokens, role, send=send, pacer=pacer))
    return results


# ── Today's results, for the Accounts page and to know whether today's automatic run happened ─────

class Journal:
    """`checkin.json` beside the sign-ins: the last results per sign-in and the day they're from."""

    def __init__(self, folder):
        self.path = Path(folder) / "checkin.json"

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def results(self, pid, day=None) -> list[Result] | None:
        """The results recorded for this sign-in on `day` (today by default), or None."""
        entry = self._load().get(pid)
        if not isinstance(entry, dict) or entry.get("day") != (day or today()):
            return None
        found = []
        for row in entry.get("results") or ():
            try:
                found.append(Result(**row))
            except TypeError:
                continue
        return found

    def done_today(self, pid) -> bool:
        """Checked in today with nothing left that a later try could fix (captchas and first-bind
        pages need the user; network and other failures are worth another go)."""
        found = self.results(pid)
        return found is not None and all(r.ok or r.state in ("captcha", "first_bind") for r in found)

    def record(self, pid, results, day=None):
        from module.accounts.files import write_bytes
        data = self._load()
        data[pid] = {"day": day or today(), "at": datetime.now().isoformat(timespec="seconds"),
                     "results": [asdict(r) for r in results]}
        write_bytes(self.path, json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"))

    def forget(self, pid):
        data = self._load()
        if data.pop(pid, None) is not None:
            from module.accounts.files import write_bytes
            write_bytes(self.path, json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8"))


def journal(store) -> Journal:
    return Journal(store.folder)


def summary(results) -> tuple[int, int]:
    """(done, total) over the characters; a sign-in-level problem counts as one."""
    return sum(1 for r in results if r.ok), len(results)


__all__ = ["GAMES", "Game", "Journal", "Result", "STATE_TEXT", "check_in", "check_in_role", "checkable_roles",
           "role_key",
           "chosen_roles", "journal", "summary", "supported", "today"]
