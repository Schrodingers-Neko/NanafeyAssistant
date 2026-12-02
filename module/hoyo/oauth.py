"""HoYoLAB sign-in with a Google / Apple / Facebook / X account (PLAN.md, M5 step 1, sign-in methods (e)). No Qt.

HoYoverse's own sign-in page for these (`third-party-oauth.html`) hands its result back by going to
`about:blank#token=...`, which only an embedded browser can see. Nanafey's window is Qt, and pywebview has to
own a process's main thread, so the browser runs as a separate small process (module.hoyo.oauth_window):
this module starts it, reads its one-line JSON answer from a pipe and closes it again. The token it brings
back goes straight to `hoyolab.sign_in_with_third_party`, which returns an stoken like the password sign-in.

The browser is Microsoft Edge WebView2 (spike S11). Most Windows 10 / 11 PCs have its runtime; `runtime()`
says whether this one does, so the dialog can point to the password sign-in when it doesn't.

Nothing here logs or keeps the token. Ported in part from FufuLauncher (MIT):
`Services/MiHoYo/Passport/OverseaThirdPartyOAuth.cs`, `Views/Windows/OverseaOAuthWindow.xaml.cs`.

Portions ported from FufuLauncher, Copyright (c) 2025 Dev. CodeCubist, licensed under the MIT License.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import uuid
from dataclasses import dataclass
from importlib.util import find_spec
from urllib.parse import quote, unquote, urlencode

OAUTH_PAGE = "https://account.hoyoverse.com/single-page/third-party-oauth.html"
CALLBACK = "about:blank"
WINDOW_TIMEOUT = 10 * 60        # The window closes itself after this long (seconds)
CLOSE_GRACE = 3                 # After asking the window to close, how long before it's ended by force
MAX_ANSWER = 64 * 1024          # The window's answer is one short JSON line; more than this is ignored
WEBVIEW2_CLIENT = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


@dataclass(frozen=True)
class Provider:
    key: str            # Used on the command line and in the UI
    name: str           # As the provider calls itself (not translated)
    code: str           # HoYoverse's `thirdparty_type`
    client_id: str
    extra: tuple        # Provider-specific query parameters


PROVIDERS = {provider.key: provider for provider in (
    Provider("google", "Google", "gl", "332303543001-mt3n63m59a8o33vs496a55ct6l42vipc.apps.googleusercontent.com",
             (("scope", "email profile openid"), ("response_type", "id_token token"))),
    Provider("apple", "Apple", "ap", "com.hoyoverse.platoversealogin",
             (("response_mode", "fragment"), ("response_id", "code id_token"))),
    Provider("facebook", "Facebook", "fb", "2099441543493930",
             (("scope", "email"), ("response_type", "token"))),
    Provider("twitter", "X", "tw", "R1liQ2o1TE8xWW43MUJaRFZzenE6MTpjaQ",
             (("scope", "users.read tweet.read"),)),
)}


def hoyo_language(language: str) -> str:
    """Nanafey's language code (zh_CN) as HoYoverse's pages take it (zh-cn)."""
    return (language or "zh_CN").replace("_", "-").lower()


def login_url(provider: str, language: str = "zh_CN", message_id: str = "") -> str:
    p = PROVIDERS[provider]
    query = [("client_id", p.client_id), ("route", p.key), ("callback_method", "deeplink"),
             ("message_id", message_id or str(uuid.uuid4())), ("lang", hoyo_language(language)),
             ("scheme", CALLBACK), *p.extra]
    return OAUTH_PAGE + "?" + urlencode(query, quote_via=quote)


def token_from(url) -> str | None:
    """The token in HoYoverse's hand-off address (`about:blank#token=...`), or None if this isn't one.
    Like Fufu, the first value counts when there's no `token` key, unless it names an error."""
    if not isinstance(url, str) or not url.lower().startswith(CALLBACK):
        return None
    rest = url[len(CALLBACK):]
    if rest[:1] not in ("#", "?"):
        return None
    pairs = []
    for part in rest[1:].replace("?", "&").replace("#", "&").split("&"):
        key, sep, value = part.partition("=")
        if sep:
            pairs.append((key.lower(), unquote(value)))
    values = dict(pairs)
    if values.get("token"):
        return values["token"]
    if pairs and pairs[0][1] and "error" not in pairs[0][0]:
        return pairs[0][1]
    return None


def is_hand_off(url) -> bool:
    """HoYoverse's page has finished: it went to about:blank with something after it (a token or not)."""
    return isinstance(url, str) and url.lower().startswith(CALLBACK) and url[len(CALLBACK):][:1] in ("#", "?")


# ── Is the browser there? ─────────────────────────────────────────────────────────────────────────

def runtime() -> str:
    """The installed WebView2 runtime's version, or "" when there isn't one (or this isn't Windows)."""
    if sys.platform != "win32":
        return ""
    try:
        import winreg
    except ImportError:
        return ""
    places = ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + WEBVIEW2_CLIENT),
              (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + WEBVIEW2_CLIENT),
              (winreg.HKEY_CURRENT_USER, "SOFTWARE\\" + WEBVIEW2_CLIENT))
    for root, path in places:
        try:
            with winreg.OpenKey(root, path) as key:
                version = str(winreg.QueryValueEx(key, "pv")[0] or "")
        except OSError:
            continue
        if version and version.strip("0.") != "":
            return version
    return ""


def available() -> str:
    """"" when the sign-in window can open; otherwise why not: "platform", "runtime" or "package"."""
    if sys.platform != "win32":
        return "platform"
    if not runtime():
        return "runtime"
    if not getattr(sys, "frozen", False) and find_spec("webview") is None:
        return "package"
    return ""


# ── The window process ────────────────────────────────────────────────────────────────────────────

def command(provider: str, language: str) -> tuple[list, str | None]:
    """How to start the sign-in window: the launcher itself when packaged (app.py hands the arguments
    over), the module from source. Returns (arguments, working folder)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--oauth-window", provider, language], None
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return [sys.executable, "-m", "module.hoyo.oauth_window", provider, language], root


def launch(provider: str, language: str = "zh_CN"):
    """Start the sign-in window. Raises KeyError for an unknown provider, OSError if it can't start."""
    PROVIDERS[provider]
    args, cwd = command(provider, language)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.Popen(args, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, creationflags=flags)


@dataclass(frozen=True)
class Answer:
    token: str = ""             # Set when the user signed in
    code: str = ""              # HoYoverse's thirdparty_type for it
    error: str = ""             # "timeout", "runtime", "start" or "unreadable"; empty when cancelled or signed in

    @property
    def cancelled(self):
        return not self.token and not self.error


def read_answer(process, provider: str) -> Answer:
    """Wait for the window to finish and read what it says. Blocks: run it off the GUI thread."""
    try:
        raw = process.stdout.read(MAX_ANSWER)
    except (OSError, ValueError):
        raw = b""
    try:
        process.wait(timeout=CLOSE_GRACE + 2)
    except subprocess.TimeoutExpired:
        process.kill()
    line = raw.decode("utf-8", "replace").strip().splitlines()[-1:] if raw else []
    if not line:
        return Answer()
    try:
        answer = json.loads(line[0])
    except ValueError:
        return Answer(error="unreadable")
    if not isinstance(answer, dict):
        return Answer(error="unreadable")
    token = answer.get("token")
    if isinstance(token, str) and token:
        return Answer(token=token, code=PROVIDERS[provider].code)
    error = answer.get("error")
    return Answer(error=str(error)) if error else Answer()


def close(process):
    """Ask the window to close (it watches its input) and end it if it hasn't after CLOSE_GRACE seconds.
    Doesn't block."""
    if process is None or process.poll() is not None:
        return
    try:
        process.stdin.close()
    except (OSError, ValueError):
        pass

    def force():
        if process.poll() is None:
            try:
                process.kill()
            except OSError:
                pass
    timer = threading.Timer(CLOSE_GRACE, force)
    timer.daemon = True
    timer.start()


def kill(process):
    if process is not None and process.poll() is None:
        try:
            process.kill()
        except OSError:
            pass


__all__ = ["Answer", "PROVIDERS", "available", "close", "command", "is_hand_off", "kill", "launch", "login_url",
           "read_answer", "runtime", "token_from"]
