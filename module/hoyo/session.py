"""Keeping a Miyoushe / HoYoLAB sign-in alive (PLAN.md, M5 step 1, step 3). No Qt.

A sign-in holds an stoken (long-lived) and web cookies (`ltoken`, `cookie_token`) that lapse on their own.
`refresh` tries the saved cookies first (loading the profile and roles proves they still work); only when
those are refused does it get new ones from the stoken, which on Miyoushe can mean the slower web-QR
route. Only when the stoken itself is refused is the sign-in really gone: `SignedOut`, and the user has to
sign in again. The window (PassportModel) and, later, the daily check-in task use the same function.
"""
from __future__ import annotations

from . import client
from .client import HoyoError

# Answers to a web call meaning "these cookies aren't accepted any more" (the stoken may still be fine).
COOKIE_REFUSED = (-100, -1004, -10001, 10001)
# Answers to the stoken exchange meaning the stoken itself is refused: sign in again.
SIGNED_OUT_CODES = (-100, -1004, -3101, -10001, 10001)


class SignedOut(HoyoError):
    """The stoken isn't accepted any more; only signing in again helps."""


def _calls(server, device, send):
    if server == "global":
        from . import hoyolab
        return (lambda tokens: hoyolab.exchange_web_tokens(device, tokens, send=send),
                lambda tokens: hoyolab.profile(device, tokens, send=send),
                lambda tokens: hoyolab.roles(device, tokens, send=send))
    return (lambda tokens: client.exchange_web_tokens(device, tokens, send=send),
            lambda tokens: client.profile(tokens, send=send),
            lambda tokens: client.roles(tokens, send=send))


def refresh(store, pid, *, send=client.default_send, log=None):
    """Bring a saved sign-in up to date: profile, roles and, if they lapsed, new web cookies. Returns the
    saved Passport. Raises SignedOut, or HoyoError for anything else (network, a refusal to retry later)."""
    passport, tokens = store.get(pid), store.tokens(pid)
    if passport is None or tokens is None:
        raise HoyoError("找不到这个登录")
    exchange, profile, roles = _calls(passport.server, store.device(), send)
    if tokens.cookie_token and tokens.ltoken:
        try:
            return store.save(passport.server, tokens, profile(tokens), roles(tokens))
        except client.CaptchaRequired:
            raise
        except HoyoError as error:
            if error.code not in COOKIE_REFUSED:
                raise
            if log is not None:
                log.info("米游社 / HoYoLAB 网页凭据已过期，正在用登录凭据换新的")
    try:
        tokens = exchange(tokens)
    except client.CaptchaRequired:
        raise
    except HoyoError as error:
        if error.code in SIGNED_OUT_CODES:
            raise SignedOut(str(error), error.code) from None
        raise
    store.save(passport.server, tokens)
    return store.save(passport.server, tokens, profile(tokens), roles(tokens))
