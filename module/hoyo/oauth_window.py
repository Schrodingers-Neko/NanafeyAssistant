"""The HoYoLAB third-party sign-in window, run as its own process (module.hoyo.oauth explains why).

    python -m module.hoyo.oauth_window <google|apple|facebook|twitter> <language>
    Nanafey Launcher.exe --oauth-window <provider> <language>        (packaged; app.py hands over)

Opens HoYoverse's sign-in page for the provider in a private WebView2 window (no cookies kept, nothing
shared with other sign-ins) and waits for the page's hand-off to `about:blank#token=...`. Then it writes
one JSON line to its output and exits:

    {"token": "..."}        signed in
    {"cancelled": true}     the user closed the window, or Nanafey closed its input (dialog cancelled)
    {"error": "timeout"}    nothing happened within oauth.WINDOW_TIMEOUT
    {"error": "runtime"}    the window couldn't open (WebView2 missing or broken)

The token goes only to that pipe. Nothing else is printed, and pywebview's own logging is kept quiet.
"""
from __future__ import annotations

import json
import logging
import sys
import threading
import time

from module.hoyo import oauth

POLL = 0.2


def _say(answer: dict):
    stream = sys.stdout
    if stream is None:
        return
    try:
        stream.write(json.dumps(answer) + "\n")
        stream.flush()
    except (OSError, ValueError):
        pass


def _watch_input(close):
    """Nanafey closes this process's input to cancel, and the input ends if Nanafey itself goes away."""
    stream = sys.stdin
    if stream is None:
        return
    try:
        while stream.buffer.read(1):
            pass
    except (OSError, ValueError, AttributeError):
        return
    close("cancelled")


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    provider = argv[0] if argv else ""
    language = argv[1] if len(argv) > 1 else "zh_CN"
    if provider not in oauth.PROVIDERS:
        _say({"error": "provider"})
        return 2
    logging.getLogger("pywebview").setLevel(logging.CRITICAL)
    try:
        import webview
    except Exception:  # pywebview or pythonnet missing or broken
        _say({"error": "runtime"})
        return 1

    state = {"answer": None}
    lock = threading.Lock()
    name = oauth.PROVIDERS[provider].name
    window = webview.create_window(f"HoYoLAB · {name}", oauth.login_url(provider, language),
                                   width=480, height=720, resizable=True)

    def finish(answer):
        """Record the first answer and close the window. Safe from any thread (pywebview's own calls only)."""
        with lock:
            if state["answer"] is not None:
                return
            state["answer"] = answer
        try:
            window.destroy()
        except Exception:  # Already closing
            pass

    def watch(_window):
        deadline = time.monotonic() + oauth.WINDOW_TIMEOUT
        while state["answer"] is None:
            if time.monotonic() > deadline:
                finish({"error": "timeout"})
                return
            try:
                url = window.get_current_url()
            except Exception:  # Not ready yet, or the window is going away
                url = None
            if oauth.is_hand_off(url):
                token = oauth.token_from(url)
                finish({"token": token} if token else {"cancelled": True})
                return
            time.sleep(POLL)

    window.events.closed += lambda: finish({"cancelled": True})
    threading.Thread(target=_watch_input, args=(lambda _why: finish({"cancelled": True}),), daemon=True).start()
    try:
        webview.start(watch, window, gui="edgechromium", private_mode=True, debug=False)
    except Exception:  # The WebView2 runtime is missing or won't start
        with lock:
            if state["answer"] is None:
                state["answer"] = {"error": "runtime"}
    _say(state["answer"] or {"cancelled": True})
    return 0


if __name__ == "__main__":
    sys.exit(main())
