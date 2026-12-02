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
import os
import shutil
import sys
import tempfile
import threading
import time

from module.hoyo import oauth

POLL = 0.2
STORAGE = "NanafeyAssistant-signin"     # Under %TEMP%: one folder per window, removed afterwards
STALE_AFTER = oauth.WINDOW_TIMEOUT + 120  # Older folders belong to windows that have closed
REMOVE_FOR = 2.5    # WebView2's helpers can hold files for a moment; Nanafey waits CLOSE_GRACE + 2 s at most


def _storage_folder(now=None):
    """A fresh folder for this window's WebView2 data. Leftovers from earlier windows are cleared first:
    WebView2's crash-report helper can still hold a file when pywebview deletes its folder, which would
    otherwise leave tens of MB behind for every sign-in."""
    parent = os.path.join(tempfile.gettempdir(), STORAGE)
    now = time.time() if now is None else now
    try:
        for entry in os.scandir(parent):
            try:
                if entry.is_dir() and now - entry.stat().st_mtime > STALE_AFTER:
                    shutil.rmtree(entry.path, ignore_errors=True)
            except OSError:
                pass
    except OSError:
        pass
    os.makedirs(parent, exist_ok=True)
    return tempfile.mkdtemp(prefix="w", dir=parent)


def _remove(folder, *, wait=REMOVE_FOR, sleep=time.sleep):
    """Delete the window's folder, retrying while WebView2's processes let go of it. Best effort."""
    deadline = time.monotonic() + wait
    while True:
        shutil.rmtree(folder, ignore_errors=True)
        if not os.path.exists(folder) or time.monotonic() >= deadline:
            return not os.path.exists(folder)
        sleep(0.25)


def _say(answer: dict):
    stream = sys.stdout
    if stream is None:
        return
    try:
        stream.write(json.dumps(answer) + "\n")
        stream.flush()
    except (OSError, ValueError):
        pass


def _hang_up():
    """Close the output so Nanafey gets the answer now, not after the cleanup."""
    try:
        os.close(sys.stdout.fileno())
    except (AttributeError, OSError, ValueError):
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
        folder = _storage_folder()
    except OSError:
        folder = None   # pywebview picks its own temporary folder then
    try:
        webview.start(watch, window, gui="edgechromium", private_mode=True, storage_path=folder, debug=False)
    except Exception:  # The WebView2 runtime is missing or won't start
        with lock:
            if state["answer"] is None:
                state["answer"] = {"error": "runtime"}
    _say(state["answer"] or {"cancelled": True})
    _hang_up()
    if folder:
        _remove(folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
