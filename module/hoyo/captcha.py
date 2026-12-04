"""Miyoushe / HoYoLAB captchas, solved in the user's own browser (PLAN.md, M5 step 1, sign-in methods).

When a sign-in request answers with an `x-rpc-aigis` header, the server wants a Geetest captcha first. Its
value is JSON: `session_id`, `mmt_type` and `data` (itself JSON: Geetest v3's `gt` and `challenge`, or v4's
captcha id and `risk_type`). `CaptchaPage` serves a one-shot page on 127.0.0.1 (a random port and a random
path, nothing else answers) that loads Geetest's script from static.geetest.com, solves the captcha, and
posts the result back. The request is then sent again with `x-rpc-aigis: <session_id>;<base64 result>`,
the way FufuLauncher (GeetestService) and genshin.py do. No embedded browser.
"""
from __future__ import annotations

import base64
import json
import secrets
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TIMEOUT = 5 * 60            # The page answers for this long, then the sign-in gives up
GEETEST_V3 = "https://static.geetest.com/static/js/gt.0.5.2.js"
GEETEST_V4 = "https://static.geetest.com/v4/gt4.js"
API_SERVER_CN = "api.geetest.com"
API_SERVER_OVERSEA = "api-na.geetest.com"
API_SERVER_V4_OVERSEA = "gcaptcha4.captchami.com"


@dataclass(frozen=True)
class Challenge:
    session_id: str
    version: int            # 3 or 4
    gt: str                 # v3: gt; v4: the captcha id
    challenge: str = ""     # v3 only
    risk_type: str = ""     # v4 only
    success: bool = True    # v3: False means Geetest's offline mode
    oversea: bool = False


def parse_aigis(raw, *, oversea=False) -> Challenge | None:
    """The captcha an `x-rpc-aigis` header asks for, or None when it can't be read."""
    try:
        session = json.loads(raw) if isinstance(raw, str) else raw
        data = session.get("data")
        data = json.loads(data) if isinstance(data, str) else data
        session_id = str(session.get("session_id") or "")
    except (TypeError, ValueError, AttributeError):
        return None
    if not session_id or not isinstance(data, dict):
        return None
    gt = str(data.get("gt") or data.get("captcha_id") or "")
    if not gt:
        return None
    if data.get("challenge"):
        return Challenge(session_id, 3, gt, str(data["challenge"]), success=bool(data.get("success", 1)),
                         oversea=oversea)
    return Challenge(session_id, 4, gt, risk_type=str(data.get("risk_type") or ""), oversea=oversea)


def aigis_answer(challenge: Challenge, result: dict) -> str:
    """The `x-rpc-aigis` value that carries a solved captcha back."""
    if challenge.version == 3:
        validate = str(result.get("geetest_validate") or "")
        result = {"geetest_challenge": str(result.get("geetest_challenge") or challenge.challenge),
                  "geetest_validate": validate,
                  "geetest_seccode": str(result.get("geetest_seccode") or f"{validate}|jordan")}
    encoded = base64.b64encode(json.dumps(result, separators=(",", ":")).encode("utf-8")).decode("ascii")
    return f"{challenge.session_id};{encoded}"


def solved(challenge: Challenge, result) -> bool:
    if not isinstance(result, dict):
        return False
    if challenge.version == 3:
        return bool(result.get("geetest_validate"))
    return bool(result.get("lot_number") and result.get("pass_token"))


TEXTS = {
    "zh_CN": ("Nanafey Assistant 登录验证", "请完成下面的验证", "验证完成，可以关闭这个页面，回到 Nanafey Assistant",
              "验证没有加载出来，请回到 Nanafey Assistant 重试"),
    "en_US": ("Nanafey Assistant sign-in check", "Please complete the check below",
              "Done. You can close this page and go back to Nanafey Assistant",
              "The check didn't load. Go back to Nanafey Assistant and try again"),
}


def page_html(challenge: Challenge, *, language="zh_CN") -> str:
    title, ask, done, failed = TEXTS.get(language, TEXTS["zh_CN"])
    lang = {"zh_CN": "zh-cn", "zh_TW": "zh-tw", "ja_JP": "ja", "ko_KR": "ko"}.get(language, "en")
    if challenge.version == 3:
        options = {"gt": challenge.gt, "challenge": challenge.challenge, "offline": not challenge.success,
                   "new_captcha": True, "product": "bind", "lang": lang, "protocol": "https://",
                   "api_server": API_SERVER_OVERSEA if challenge.oversea else API_SERVER_CN}
        script, init = GEETEST_V3, "initGeetest"
    else:
        options = {"captchaId": challenge.gt, "product": "bind", "language": lang}
        if challenge.risk_type:
            options["riskType"] = challenge.risk_type
        if challenge.oversea:
            options["apiServers"] = [API_SERVER_V4_OVERSEA]
        script, init = GEETEST_V4, "initGeetest4"
    texts = json.dumps({"done": done, "failed": failed}, ensure_ascii=False)
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{title}</title>
<style>
  body {{ margin: 0; height: 100vh; display: flex; flex-direction: column; align-items: center;
         justify-content: center; gap: 16px; font: 16px 'Microsoft YaHei UI', 'Segoe UI', sans-serif;
         background: #f3f3f3; color: #1b1b1b; }}
  #status {{ color: #616161; }}
</style></head>
<body><div>{ask}</div><div id="status"></div>
<script src="{script}"></script>
<script>
  var texts = {texts};
  function report(value) {{
    fetch("result", {{method: "POST", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify(value)}})
      .then(function () {{ document.getElementById("status").textContent = value.error ? texts.failed : texts.done;
                           try {{ window.close(); }} catch (e) {{}} }});
  }}
  try {{
    {init}({json.dumps(options)}, function (captcha) {{
      captcha.onReady(function () {{ captcha.{"verify" if challenge.version == 3 else "showCaptcha"}(); }});
      captcha.onSuccess(function () {{ report(captcha.getValidate()); }});
      captcha.onError(function () {{ report({{error: 1}}); }});
    }});
  }} catch (e) {{ report({{error: 1}}); }}
</script></body></html>"""


class CaptchaPage:
    """Serves one captcha page on 127.0.0.1 until it's answered, cancelled or TIMEOUT passes."""

    def __init__(self, challenge: Challenge, *, language="zh_CN"):
        self.challenge = challenge
        self.token = secrets.token_urlsafe(18)
        self.html = page_html(challenge, language=language).encode("utf-8")
        self.result = None
        self.outcome = ""      # After wait(): solved / error / unsolved / timeout / cancelled
        self._answered = threading.Event()
        page = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):  # Quiet: nothing about the captcha goes to the console or log.
                pass

            def _send(self, code, body=b"", kind="text/plain; charset=utf-8"):
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path in (f"/{page.token}/", f"/{page.token}"):
                    self._send(200, page.html, "text/html; charset=utf-8")
                else:
                    self._send(404)

            def do_POST(self):
                if self.path != f"/{page.token}/result" or page._answered.is_set():
                    self._send(404)
                    return
                try:
                    length = min(int(self.headers.get("Content-Length") or 0), 64 * 1024)
                    page.result = json.loads(self.rfile.read(length) or b"null")
                except (ValueError, OSError):
                    page.result = None
                page._answered.set()
                self._send(200, b"ok")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, name="captcha-page", daemon=True)
        self.thread.start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}/{self.token}/"

    def wait(self, *, cancelled=lambda: False, timeout=TIMEOUT, step=0.2, clock=time.monotonic):
        """The solved result (a dict), or None if it failed, was cancelled or timed out (`outcome` says
        which). Closes the page."""
        deadline = clock() + timeout
        try:
            while not self._answered.wait(step):
                if cancelled():
                    self.outcome = "cancelled"
                    return None
                if clock() > deadline:
                    self.outcome = "timeout"
                    return None
            if solved(self.challenge, self.result):
                self.outcome = "solved"
                return self.result
            self.outcome = "error" if isinstance(self.result, dict) and self.result.get("error") else "unsolved"
            return None
        finally:
            self.close()

    def close(self):
        try:
            self.server.shutdown()
            self.server.server_close()
        except OSError:
            pass
