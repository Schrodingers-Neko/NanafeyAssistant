"""HoYoLAB (global) sign-in and account calls (PLAN.md, M5 step 1, sign-in methods (c)).

Account (email or username) and password through the endpoint the HoYoPlay launcher uses
(`appLoginByPassword`), or with what HoYoverse's Google / Apple / Facebook / X page hands back
(`appLoginByThirdParty`, module.hoyo.oauth); both return an stoken, so the sign-in can refresh itself. Two checks may come
first: a Geetest captcha (`CaptchaRequired`, solved in the user's browser, module.hoyo.captcha) and, on a
new device, a code sent to the account's email (`VerificationRequired`: the action-ticket calls below,
then the sign-in again with the verified ticket). Then the stoken gets the web cookies, the profile and the
roles. Ported from FufuLauncher (MIT): `Services/MiHoYo/Passport/OverseaPassportClient.cs`,
`Views/Dialogs/OverseaEmailVerificationDialog`, `Services/Account/UserInfoService.cs`.

The account and password are RSA-encrypted before they leave, used for the one request, and never stored,
logged or put in an error message. Same `send` as module.hoyo.client, so tests run offline.

Portions ported from FufuLauncher, Copyright (c) 2025 Dev. CodeCubist, licensed under the MIT License.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass

from .client import (CaptchaRequired, Device, HoyoError, Profile, Role, Tokens, VerificationRequired, _call, _json,
                     default_send, profile_from, roles_from, rsa_encrypt)

OS_PASSPORT = "https://sg-public-api.hoyoverse.com"
APP_LOGIN = OS_PASSPORT + "/account/ma-passport/api/appLoginByPassword"
APP_LOGIN_THIRD_PARTY = OS_PASSPORT + "/account/ma-passport/api/appLoginByThirdParty"
ACTION_TICKET_INFO = OS_PASSPORT + "/account/ma-verifier/api/getActionTicketInfo"
EMAIL_CAPTCHA = OS_PASSPORT + "/account/ma-verifier/api/createEmailCaptchaByActionTicket"
VERIFY_ACTION = OS_PASSPORT + "/account/ma-verifier/api/verifyActionTicketPartly"
OS_LTOKEN_BY_STOKEN = "https://api-account-os.hoyoverse.com/account/auth/api/getLTokenBySToken"
OS_COOKIE_TOKEN_BY_STOKEN = "https://api-account-os.hoyoverse.com/account/auth/api/getCookieAccountInfoBySToken"
OS_USER_FULL_INFO = "https://bbs-api-os.hoyolab.com/community/painter/wapi/user/full"
OS_GAME_ROLES = "https://api-os-takumi.hoyoverse.com/binding/api/getUserGameRolesByCookie"
APP_ID_HYP_OS = "ddxf6vlr1reo"
EMAIL_METHOD = 2
OS_PUBLIC_KEY = """-----BEGIN PUBLIC KEY-----
MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEA4PMS2JVMwBsOIrYWRluY
wEiFZL7Aphtm9z5Eu/anzJ09nB00uhW+ScrDWFECPwpQto/GlOJYCUwVM/raQpAj
/xvcjK5tNVzzK94mhk+j9RiQ+aWHaTXmOgurhxSp3YbwlRDvOgcq5yPiTz0+kSeK
ZJcGeJ95bvJ+hJ/UMP0Zx2qB5PElZmiKvfiNqVUk8A8oxLJdBB5eCpqWV6CUqDKQ
KSQP4sM0mZvQ1Sr4UcACVcYgYnCbTZMWhJTWkrNXqI8TMomekgny3y+d6NX/cFa6
6jozFIF4HCX5aW8bp8C8vq2tFvFbleQ/Q3CU56EWWKMrOcpmFtRmC18s9biZBVR/
8QIDAQAB
-----END PUBLIC KEY-----"""


def _hyp_device_id(device: Device):
    """HoYoPlay sends a 53-character device id. Derived from this install's id so it stays the same:
    a stable device is what keeps HoYoverse from asking for the email code on every sign-in."""
    digest = hashlib.sha256(("nanafey-hyp:" + device.device_id).encode()).hexdigest()
    return (digest + hashlib.sha256(digest.encode()).hexdigest())[:53]


def _bbs_device_id(device: Device):
    return str(uuid.UUID(hex=hashlib.md5(("nanafey-bbs-os:" + device.device_id).encode()).hexdigest()))


def _login_headers(device, aigis="", verify=""):
    headers = {"User-Agent": "HYPContainer/1.1.4.133", "Accept": "application/json",
               "x-rpc-app_id": APP_ID_HYP_OS, "x-rpc-client_type": "3", "x-rpc-device_id": _hyp_device_id(device)}
    if aigis:
        headers["x-rpc-aigis"] = aigis
    if verify:
        headers["x-rpc-verify"] = verify
    return headers


def _bbs_headers(device, cookie="", aigis=""):
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) miHoYoBBSOversea/2.54.0",
               "Accept": "application/json", "x-rpc-app_version": "2.54.0", "x-rpc-client_type": "5",
               "x-rpc-language": "zh-cn", "x-rpc-device_id": _bbs_device_id(device)}
    if cookie:
        headers["Cookie"] = cookie
    if aigis:
        headers["x-rpc-aigis"] = aigis
    return headers


# ── Sign-in ────────────────────────────────────────────────────────────────────────────────────────

def sign_in_with_password(device: Device, account: str, password: str, *, aigis="", verify="",
                          send=default_send) -> Tokens:
    """Raises CaptchaRequired (solve, then call again with `aigis`), VerificationRequired (email code,
    then call again with `verify=verified_risk(...)`) or HoyoError (a wrong password and the like)."""
    body = _json({"account": rsa_encrypt(account, OS_PUBLIC_KEY), "password": rsa_encrypt(password, OS_PUBLIC_KEY)})
    data = _call(send, "POST", APP_LOGIN, _login_headers(device, aigis, verify), body=body, what="HoYoLAB 登录")
    return _tokens_from(data)


def sign_in_with_third_party(device: Device, code: str, token: str, *, aigis="", verify="",
                             send=default_send) -> Tokens:
    """Sign in with what HoYoverse's Google / Apple / Facebook / X page handed back (module.hoyo.oauth):
    `code` is its thirdparty_type (gl, ap, fb, tw). Same answers and checks as sign_in_with_password."""
    body = _json({"thirdparty_type": code, "token": token})
    data = _call(send, "POST", APP_LOGIN_THIRD_PARTY, _login_headers(device, aigis, verify), body=body,
                 what="HoYoLAB 登录")
    return _tokens_from(data)


def _tokens_from(data) -> Tokens:
    token = data.get("token") if isinstance(data.get("token"), dict) else {}
    user = data.get("user_info") if isinstance(data.get("user_info"), dict) else {}
    stoken, stuid, mid = str(token.get("token") or ""), str(user.get("aid") or ""), str(user.get("mid") or "")
    if not (stoken and stuid and mid):
        raise HoyoError("HoYoLAB 登录：返回的登录信息不完整")
    return Tokens(stuid=stuid, mid=mid, stoken=stoken)


# ── The email check on a new device ────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class EmailCheck:
    risk: dict          # The `x-rpc-verify` answer: risk_ticket and verify_str
    ticket: str         # The action ticket inside verify_str
    email: str = ""     # Masked, as HoYoverse shows it
    sent: bool = False  # HoYoverse already sent a code


def parse_risk(raw) -> dict | None:
    """The `x-rpc-verify` header as a dict with a ticket to verify, or None."""
    try:
        risk = json.loads(raw) if isinstance(raw, str) else dict(raw)
        verify = risk.get("verify_str")
        verify = json.loads(verify) if isinstance(verify, str) else verify
    except (TypeError, ValueError, AttributeError):
        return None
    if not isinstance(verify, dict) or not verify.get("ticket"):
        return None
    return {"risk": risk, "ticket": str(verify["ticket"])}


def _ticket_body(ticket, **extra):
    return _json({"action_type": "verify_for_component", "action_ticket": ticket, **extra})


def email_check(device: Device, raw_risk, *, send=default_send) -> EmailCheck:
    """What the email check is about: the masked address and whether a code went out already."""
    parsed = parse_risk(raw_risk)
    if parsed is None:
        raise HoyoError("HoYoLAB 登录：需要验证，但没能读取验证信息")
    body = _ticket_body(parsed["ticket"])
    data = _call(send, "POST", ACTION_TICKET_INFO, _bbs_headers(device), body=body, what="读取邮箱验证")
    user = data.get("user_info") if isinstance(data.get("user_info"), dict) else {}
    return EmailCheck(parsed["risk"], parsed["ticket"], str(user.get("email") or ""), bool(data.get("captcha_sent")))


def send_email_code(device: Device, check: EmailCheck, *, aigis="", send=default_send):
    """Ask HoYoverse to email a code. May raise CaptchaRequired."""
    _call(send, "POST", EMAIL_CAPTCHA, _bbs_headers(device, aigis=aigis), body=_ticket_body(check.ticket),
          what="发送邮箱验证码")


def verify_email_code(device: Device, check: EmailCheck, code: str, *, send=default_send) -> str:
    """Check the emailed code. Returns the `x-rpc-verify` value to sign in again with."""
    body = _ticket_body(check.ticket, email_captcha=code, verify_method=EMAIL_METHOD)
    _call(send, "POST", VERIFY_ACTION, _bbs_headers(device), body=body, what="邮箱验证")
    return _json({**check.risk, "verify_str": None})


# ── After signing in ──────────────────────────────────────────────────────────────────────────────

def exchange_web_tokens(device: Device, tokens: Tokens, *, send=default_send) -> Tokens:
    """HoYoLAB's web cookies (ltoken_v2, cookie_token_v2) from the stoken."""
    cookie = tokens.stoken_cookie()
    lt = _call(send, "GET", OS_LTOKEN_BY_STOKEN, _bbs_headers(device, cookie), what="获取 HoYoLAB 网页凭据")
    ct = _call(send, "GET", OS_COOKIE_TOKEN_BY_STOKEN, _bbs_headers(device, cookie), what="获取 HoYoLAB 网页凭据")
    ltoken, cookie_token = str(lt.get("ltoken") or ""), str(ct.get("cookie_token") or "")
    if not (ltoken and cookie_token):
        raise HoyoError("获取 HoYoLAB 网页凭据：返回内容不完整")
    return Tokens(tokens.stuid, tokens.mid, tokens.stoken, cookie_token, ltoken, v2=True)


def profile(device: Device, tokens: Tokens, *, send=default_send) -> Profile:
    data = _call(send, "GET", OS_USER_FULL_INFO, _bbs_headers(device, tokens.web_cookie()), what="读取 HoYoLAB 资料")
    return profile_from(data, tokens)


def roles(device: Device, tokens: Tokens, game_biz=None, *, send=default_send) -> tuple[Role, ...]:
    params = {"game_biz": game_biz} if game_biz else None
    data = _call(send, "GET", OS_GAME_ROLES, _bbs_headers(device, tokens.web_cookie()), params=params,
                 what="读取 HoYoLAB 游戏角色")
    return roles_from(data)


__all__ = ["CaptchaRequired", "EmailCheck", "VerificationRequired", "email_check", "exchange_web_tokens",
           "parse_risk", "profile", "roles", "send_email_code", "sign_in_with_password",
           "sign_in_with_third_party", "verify_email_code"]
