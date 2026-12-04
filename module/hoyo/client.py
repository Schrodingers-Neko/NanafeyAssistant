"""Miyoushe (CN) passport sign-in and account calls (PLAN.md, M5 step 1).

Ported from FufuLauncher (MIT): the app QR sign-in and token exchange in `LoginQrWindow` /
`Services/MiHoYo/Passport/PassportClient.cs`, the profile and role calls in
`Services/Account/UserInfoService.cs`, and `Services/AuthTicket/AuthTicketService.cs`. Plain HTTP, no Qt.
Every call takes an injectable `send(method, url, headers, params, body) -> (status, json[, cookies[,
headers]])` so tests run offline. Tokens, phone numbers, codes and passwords are never logged or put in an
exception message.

Portions ported from FufuLauncher, Copyright (c) 2025 Dev. CodeCubist, licensed under the MIT License.
"""
from __future__ import annotations

import hashlib
import json
import random
import string
import time
import uuid
from dataclasses import dataclass, field

PASSPORT = "https://passport-api.mihoyo.com"
APP_QR_CREATE = PASSPORT + "/account/ma-cn-passport/app/createQRLogin"
APP_QR_QUERY = PASSPORT + "/account/ma-cn-passport/app/queryQRLoginStatus"
APP_QR_SCAN = PASSPORT + "/account/ma-cn-passport/app/scanQRLogin"
APP_QR_CONFIRM = PASSPORT + "/account/ma-cn-passport/app/confirmQRLogin"
WEB_QR_CREATE = PASSPORT + "/account/ma-cn-passport/web/createQRLogin"
WEB_QR_QUERY = PASSPORT + "/account/ma-cn-passport/web/queryQRLoginStatus"
COOKIE_TOKEN_BY_STOKEN = PASSPORT + "/account/auth/api/getCookieAccountInfoBySToken"
LTOKEN_BY_STOKEN = PASSPORT + "/account/auth/api/getLTokenBySToken"
AUTH_TICKET_BY_GAME_BIZ = PASSPORT + "/account/ma-cn-verifier/app/createAuthTicketByGameBiz"
LOGIN_CAPTCHA = PASSPORT + "/account/ma-cn-verifier/verifier/createLoginCaptcha"
LOGIN_BY_MOBILE = PASSPORT + "/account/ma-cn-passport/app/loginByMobileCaptcha"
USER_FULL_INFO = "https://bbs-api.miyoushe.com/user/wapi/getUserFullInfo"
GAME_ROLES = "https://api-takumi.mihoyo.com/binding/api/getUserGameRolesByCookie"

# Header salts and client ids, as FufuLauncher uses them (Constants/MiHoYo).
SALT_QR = "dDIQHbKOdaPaLuvQKVzUzqdeCaxjtaPV"        # MiyakoApp: app QR sign-in
SALT_PASSPORT = "JwYDpKvLj6MrMqqYU6jTKF17KNO2PXoS"  # PassportProd: stoken exchanges
SALT_USER = "xV8v4Qu54lUKrEYFZkJhB8cuoh9NXmz9"      # profile and role calls
APP_ID_PASSPORT = "bll8iq97cem8"
APP_ID_GAME_COMBO = "ddxf5dufpuyo"
# (connect, read) seconds. Connecting is retried address by address (bbs-api.miyoushe.com has six), each
# with the connect timeout, so it's kept short: 30 s at most there on a bad network, not 90.
TIMEOUT = (5, 15)
QR_EXPIRED = (-3501, -106)
MOBILE = r"1[3-9]\d{9}"      # A mainland China mobile number (11 digits); +86 is the only area code here
# Miyoushe's public key for the phone number in a sign-in request (FufuLauncher PassportRsaCrypto, CN).
CN_PUBLIC_KEY = """-----BEGIN PUBLIC KEY-----
MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDDvekdPMHN3AYhm/vktJT+YJr7
cI5DcsNKqdsx5DZX0gDuWFuIjzdwButrIYPNmRJ1G8ybDIF7oDW2eEpm5sMbL9zs
9ExXCdvqrn51qELbqj0XxtMTIpaCHFSI50PfPpTFV9Xt/hmyVwokoOXFlAEgCn+Q
CgGs52bFoYMtyi+xEQIDAQAB
-----END PUBLIC KEY-----"""


class HoyoError(RuntimeError):
    """A Miyoushe call failed. `code` is the API's retcode (or None for network / HTTP errors)."""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


class CaptchaRequired(HoyoError):
    """The server wants a captcha first. `aigis` is its `x-rpc-aigis` header (module.hoyo.captcha reads it);
    send the request again with the solved answer."""

    def __init__(self, message, code, aigis):
        super().__init__(message, code)
        self.aigis = aigis


class VerificationRequired(HoyoError):
    """HoYoverse wants the account's email to confirm a sign-in from a new device. `risk` is its
    `x-rpc-verify` header (module.hoyo.hoyolab reads it)."""

    def __init__(self, message, code, risk):
        super().__init__(message, code)
        self.risk = risk


def rsa_encrypt(text, public_key=CN_PUBLIC_KEY):
    """Base64 of PKCS#1 v1.5 RSA, how Miyoushe / HoYoverse take phone numbers and passwords."""
    import base64
    from Cryptodome.Cipher import PKCS1_v1_5
    from Cryptodome.PublicKey import RSA
    cipher = PKCS1_v1_5.new(RSA.import_key(public_key))
    return base64.b64encode(cipher.encrypt(text.encode("utf-8"))).decode("ascii")


@dataclass(frozen=True)
class Device:
    """A stable device id for this install; a generic name and model, never the PC's real name."""
    device_id: str
    name: str = "Nanafey Assistant"
    model: str = "PC"
    sys_version: str = "10"

    @staticmethod
    def new():
        return Device(uuid.uuid4().hex)


@dataclass
class Tokens:
    """What a signed-in passport holds. Treat as secret; see store.py."""
    stuid: str
    mid: str
    stoken: str
    cookie_token: str = ""
    ltoken: str = ""
    v2: bool = False        # The web tokens are the *_v2 kind (from the web QR fallback)

    def __repr__(self):  # Never show tokens, even in a traceback.
        return f"Tokens(stuid={self.stuid!r}, web={bool(self.cookie_token and self.ltoken)}, v2={self.v2})"

    def web_cookie(self):
        """The cookie Miyoushe's web APIs read (profile, roles, auth ticket)."""
        if self.v2:
            parts = [f"account_id_v2={self.stuid}", f"cookie_token_v2={self.cookie_token}",
                     f"account_mid_v2={self.mid}", f"ltoken_v2={self.ltoken}", f"ltuid_v2={self.stuid}",
                     f"ltmid_v2={self.mid}"]
        else:
            parts = [f"account_id={self.stuid}", f"cookie_token={self.cookie_token}", f"ltoken={self.ltoken}",
                     f"ltuid={self.stuid}"]
        return "; ".join(parts)

    def stoken_cookie(self):
        return f"mid={self.mid}; stoken={self.stoken}; stuid={self.stuid}"


@dataclass(frozen=True)
class Profile:
    uid: str
    nickname: str
    avatar_url: str
    pendant_url: str = ""
    ip_region: str = ""


@dataclass(frozen=True)
class Role:
    game_biz: str
    region: str
    game_uid: str
    nickname: str
    level: int = 0
    region_name: str = ""


@dataclass(frozen=True)
class QrCode:
    url: str        # What the QR image encodes
    ticket: str     # What the status poll sends back


@dataclass
class QrStatus:
    state: str                      # "created", "scanned", "confirmed" or "expired"
    tokens: Tokens | None = field(default=None, repr=False)


def _random_letters(length):
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=length))


def ds_gen2(salt, body="", query=""):
    """`t,r,md5(salt=…&t=…&r=…&b=…&q=…)` with a six-letter r (Fufu's CalculateDsGen2)."""
    t = str(int(time.time()))
    r = _random_letters(6)
    digest = hashlib.md5(f"salt={salt}&t={t}&r={r}&b={body}&q={query}".encode()).hexdigest()
    return f"{t},{r},{digest}"


def ds_plain(salt):
    """`t,r,md5(salt=…&t=…&r=…)` with a six-digit r (Fufu's UserInfoService.GenerateDS)."""
    t = str(int(time.time()))
    r = str(random.randint(100000, 200000))
    digest = hashlib.md5(f"salt={salt}&t={t}&r={r}".encode()).hexdigest()
    return f"{t},{r},{digest}"


def _device_headers(device: Device):
    return {"x-rpc-device_id": device.device_id, "x-rpc-device_name": device.name,
            "x-rpc-device_model": device.model, "x-rpc-sys_version": device.sys_version}


def _qr_headers(device, body, client_type="3", cookie=""):
    extra = {"Cookie": cookie} if cookie else {}
    return {"User-Agent": "Mozilla/5.0 miHoYoBBS/2.90.1 Capture/2.2.0", "Accept": "*/*", **extra,
            "Accept-Language": "zh-cn", "x-rpc-client_type": client_type, "x-rpc-app_version": "2.90.1",
            **_device_headers(device), "x-rpc-game_biz": "bbs_cn", "x-rpc-app_id": APP_ID_PASSPORT,
            "x-rpc-sdk_version": "2.90.1", "x-rpc-account_version": "2.90.1", "DS": ds_gen2(SALT_QR, body)}


def _passport_headers(device, cookie, body=""):
    return {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) miHoYoBBS/2.95.1",
            "Accept": "application/json", "Accept-Language": "zh-cn", "Cookie": cookie, "x-rpc-aigis": "",
            "x-rpc-app_id": APP_ID_PASSPORT, "x-rpc-app_version": "2.95.1", "x-rpc-client_type": "2",
            **_device_headers(device), "x-rpc-game_biz": "bbs_cn", "x-rpc-sdk_version": "2.16.0",
            "DS": ds_gen2(SALT_PASSPORT, body)}


def _web_headers(cookie):
    return {"Cookie": cookie, "DS": ds_plain(SALT_USER), "x-rpc-device_id": uuid.uuid4().hex,
            "x-rpc-client_type": "5", "Referer": "https://act.mihoyo.com/", "Origin": "https://act.mihoyo.com",
            "User-Agent": "Mozilla/5.0 (Linux; Android 12; Unspecified Device) AppleWebKit/537.36 (KHTML, like "
                          "Gecko) Version/4.0 Chrome/103.0.5060.129 Mobile Safari/537.36 miHoYoBBS/2.93.1"}


def default_send(method, url, headers, params=None, body=None):
    import requests
    response = requests.request(method, url, headers=headers, params=params,
                                data=body.encode("utf-8") if body is not None else None, timeout=TIMEOUT)
    try:
        payload = response.json()
    except ValueError:
        payload = None
    return response.status_code, payload, response.cookies.get_dict(), {
        key.lower(): value for key, value in response.headers.items()}


def _note(text):
    """A failed request, for the log: the step, the server's retcode and message, never a request's secrets."""
    try:
        from module.logger import log
        log.warning(text)
    except Exception:  # Logging must never break a sign-in.
        pass


def _call(send, method, url, headers, *, params=None, body=None, what, with_cookies=False, expected=()):
    """The `data` of a retcode-0 answer (and the cookies it set, with_cookies). Raises HoyoError
    without the request's secrets. Retcodes in `expected` (a refusal the caller works around) aren't logged."""
    if body is not None:
        headers = {**headers, "Content-Type": "application/json"}
    try:
        answer = send(method, url, headers, params, body)
        status, payload = answer[0], answer[1]
        cookies = answer[2] if len(answer) > 2 else {}
        answer_headers = answer[3] if len(answer) > 3 else {}
    except Exception as error:  # Network problems; the message comes from the HTTP library, not our headers.
        _note(f"{what}：网络错误（{type(error).__name__}）")
        raise HoyoError(f"{what}：网络错误（{type(error).__name__}）") from None
    if status != 200 or not isinstance(payload, dict):
        _note(f"{what}：HTTP {status}")
        raise HoyoError(f"{what}：HTTP {status}")
    code = payload.get("retcode")
    if code != 0:
        message = str(payload.get("message") or "")[:200]
        aigis = (answer_headers or {}).get("x-rpc-aigis")
        if aigis:
            _note(f"{what}：服务器要求人机验证（retcode {code}，{message}，已带验证结果：{'是' if headers.get('x-rpc-aigis') else '否'}）")
            raise CaptchaRequired(f"{what}：需要先完成人机验证（{code}）", code, aigis)
        risk = (answer_headers or {}).get("x-rpc-verify")
        if risk:
            _note(f"{what}：服务器要求验证邮箱（retcode {code}，{message}）")
            raise VerificationRequired(f"{what}：需要验证邮箱（{code}）", code, risk)
        if code not in expected:
            _note(f"{what}：失败（retcode {code}，{message}）")
        raise HoyoError(f"{what}：{message or '未知错误'}（{code}）", code)
    data = payload.get("data")
    data = data if isinstance(data, dict) else {}
    return (data, cookies) if with_cookies else data


def _json(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


# ── Sign-in: scan a QR code with the Miyoushe app ──────────────────────────────────────────────────

def create_qr(device: Device, *, send=default_send) -> QrCode:
    body = _json({})
    data = _call(send, "POST", APP_QR_CREATE, _qr_headers(device, body), body=body, what="创建登录二维码")
    url, ticket = data.get("url"), data.get("ticket")
    if not url or not ticket:
        raise HoyoError("创建登录二维码：返回内容不完整")
    return QrCode(url, ticket)


def poll_qr(device: Device, qr: QrCode, *, send=default_send) -> QrStatus:
    """One status check. On "confirmed" the result carries the passport's tokens (stoken, mid, stuid)."""
    body = _json({"ticket": qr.ticket})
    try:
        data = _call(send, "POST", APP_QR_QUERY, _qr_headers(device, body), body=body, what="查询扫码状态",
                     expected=QR_EXPIRED)
    except HoyoError as error:
        if error.code in QR_EXPIRED:
            return QrStatus("expired")
        raise
    state = str(data.get("status") or "").lower()
    if state != "confirmed":
        return QrStatus(state if state in ("created", "scanned") else "created")
    user = data.get("user_info") if isinstance(data.get("user_info"), dict) else {}
    stoken = ""
    for token in data.get("tokens") or ():
        if isinstance(token, dict) and (token.get("name") in ("stoken", "stoken_v2") or token.get("token_type") == 1):
            stoken = str(token.get("token") or "")
            break
    stuid, mid = str(user.get("aid") or ""), str(user.get("mid") or "")
    if not (stoken and stuid and mid):
        raise HoyoError("扫码登录：返回的登录信息不完整")
    return QrStatus("confirmed", Tokens(stuid=stuid, mid=mid, stoken=stoken))


# ── Sign-in: a code sent to the phone (SMS) ────────────────────────────────────────────────────────

@dataclass(frozen=True)
class SmsCode:
    action_type: str        # Sent back with the code
    countdown: int = 60     # Seconds before another code can be asked for


def _sms_headers(device, body, aigis):
    headers = {key: value for key, value in _passport_headers(device, "", body).items() if key != "Cookie"}
    headers["x-rpc-aigis"] = aigis or ""
    return headers


def send_sms_code(device: Device, mobile: str, *, aigis="", send=default_send) -> SmsCode:
    """Ask Miyoushe to text a sign-in code. Raises CaptchaRequired when it wants a captcha first."""
    body = _json({"area_code": rsa_encrypt("+86"), "mobile": rsa_encrypt(mobile)})
    data = _call(send, "POST", LOGIN_CAPTCHA, _sms_headers(device, body, aigis), body=body, what="发送验证码")
    try:
        countdown = int(data.get("countdown") or 60)
    except (TypeError, ValueError):
        countdown = 60
    return SmsCode(str(data.get("action_type") or "login"), max(1, countdown))


def sign_in_with_sms(device: Device, mobile: str, code: str, action_type: str, *, aigis="",
                     send=default_send) -> Tokens:
    """Sign in with the texted code. Returns the passport's tokens (stoken, mid, stuid)."""
    body = _json({"area_code": rsa_encrypt("+86"), "action_type": action_type, "captcha": code,
                  "mobile": rsa_encrypt(mobile)})
    data = _call(send, "POST", LOGIN_BY_MOBILE, _sms_headers(device, body, aigis), body=body, what="验证码登录")
    token = data.get("token") if isinstance(data.get("token"), dict) else {}
    user = data.get("user_info") if isinstance(data.get("user_info"), dict) else {}
    stoken, stuid, mid = str(token.get("token") or ""), str(user.get("aid") or ""), str(user.get("mid") or "")
    if not (stoken and stuid and mid):
        raise HoyoError("验证码登录：返回的登录信息不完整")
    return Tokens(stuid=stuid, mid=mid, stoken=stoken)


WEB_TOKENS_REFUSED = (-464,)   # "Use the latest version": expected, the web QR route below takes over


def exchange_web_tokens(device: Device, tokens: Tokens, *, send=default_send, sleep=time.sleep) -> Tokens:
    """Fill in cookie_token and ltoken from the stoken (also how they're refreshed later).

    Asks the passport API directly first. Miyoushe refuses that for some clients ("use the latest
    version", -464), so then, as FufuLauncher does, it signs in a web QR code with the stoken (the app's
    scan and confirm calls) and takes the v2 web cookies that sign-in sets.
    """
    cookie = tokens.stoken_cookie()
    try:
        account = _call(send, "GET", COOKIE_TOKEN_BY_STOKEN, _passport_headers(device, cookie),
                        what="获取网页登录凭据", expected=WEB_TOKENS_REFUSED)
        ltoken = _call(send, "GET", LTOKEN_BY_STOKEN, _passport_headers(device, cookie), what="获取网页登录凭据",
                       expected=WEB_TOKENS_REFUSED)
        cookie_token, lt = str(account.get("cookie_token") or ""), str(ltoken.get("ltoken") or "")
        if cookie_token and lt:
            return Tokens(tokens.stuid, tokens.mid, tokens.stoken, cookie_token, lt)
    except HoyoError:
        pass
    return _web_cookies_by_qr(device, tokens, send=send, sleep=sleep)


def _web_cookies_by_qr(device, tokens, *, send, sleep):
    body = _json({})
    created = _call(send, "POST", WEB_QR_CREATE, _qr_headers(device, body, "2"), body=body,
                    what="获取网页登录凭据")
    ticket = str(created.get("ticket") or "")
    if not ticket:
        raise HoyoError("获取网页登录凭据：没有返回网页登录票据")
    auth = f"stoken={tokens.stoken}; mid={tokens.mid}"
    for url in (APP_QR_SCAN, APP_QR_CONFIRM):
        body = _json({"ticket": ticket, "token_types": ["4"]})
        _call(send, "POST", url, _qr_headers(device, body, "2", auth), body=body, what="获取网页登录凭据")
        sleep(1)
    body = _json({"ticket": ticket})
    for _ in range(3):
        data, cookies = _call(send, "POST", WEB_QR_QUERY, _qr_headers(device, body, "2"), body=body,
                              what="获取网页登录凭据", with_cookies=True)
        if str(data.get("status") or "").lower() == "confirmed":
            cookie_token = cookies.get("cookie_token_v2", "")
            ltoken = cookies.get("ltoken_v2", "")
            if cookie_token and ltoken and cookies.get("account_id_v2", tokens.stuid) == tokens.stuid:
                return Tokens(tokens.stuid, tokens.mid, tokens.stoken, cookie_token, ltoken, v2=True)
            break
        sleep(1)
    raise HoyoError("获取网页登录凭据：网页登录没有返回凭据")


# ── Account calls ───────────────────────────────────────────────────────────────────────────────────

def profile(tokens: Tokens, *, send=default_send) -> Profile:
    data = _call(send, "GET", USER_FULL_INFO, _web_headers(tokens.web_cookie()), what="读取米游社资料")
    return profile_from(data, tokens)


def profile_from(data, tokens) -> Profile:
    """Miyoushe's and HoYoLAB's user-info answers have the same shape."""
    user = data.get("user_info") if isinstance(data.get("user_info"), dict) else {}
    pendant = user.get("pendant")
    return Profile(str(user.get("uid") or tokens.stuid), str(user.get("nickname") or ""),
                   str(user.get("avatar_url") or ""), pendant if isinstance(pendant, str) else "",
                   str(user.get("ip_region") or ""))


def roles(tokens: Tokens, game_biz=None, *, send=default_send) -> tuple[Role, ...]:
    """Game roles bound to the passport; all games when game_biz is None."""
    params = {"game_biz": game_biz} if game_biz else None
    data = _call(send, "GET", GAME_ROLES, _web_headers(tokens.web_cookie()), params=params, what="读取游戏角色")
    return roles_from(data)


def roles_from(data) -> tuple[Role, ...]:
    """The role list, the same on Miyoushe and HoYoLAB; roles without a UID are left out."""
    found = []
    for item in data.get("list") or ():
        if not isinstance(item, dict) or not item.get("game_uid"):
            continue
        try:
            level = int(item.get("level") or 0)
        except (TypeError, ValueError):
            level = 0
        found.append(Role(str(item.get("game_biz") or ""), str(item.get("region") or ""), str(item["game_uid"]),
                          str(item.get("nickname") or ""), level, str(item.get("region_name") or "")))
    return tuple(found)


def auth_ticket(tokens: Tokens, game_biz, *, send=default_send) -> str:
    """A one-time ticket that logs the game in as this passport (`login_auth_ticket=<ticket>`)."""
    try:
        uid = int(tokens.stuid)
    except ValueError:
        raise HoyoError("创建登录票据：账号 ID 无效") from None
    body = _json({"game_biz": game_biz, "mid": tokens.mid, "stoken": tokens.stoken, "uid": uid})
    headers = {"User-Agent": "HYPContainer/1.1.4.133", "Accept": "application/json",
               "x-rpc-app_id": APP_ID_GAME_COMBO, "x-rpc-client_type": "3", "Cookie": tokens.web_cookie()}
    data = _call(send, "POST", AUTH_TICKET_BY_GAME_BIZ, headers, body=body, what="创建登录票据")
    ticket = str(data.get("ticket") or "")
    if not ticket:
        raise HoyoError("创建登录票据：没有返回票据")
    return ticket
