"""module.hoyo.oauth: the third-party sign-in page's address, its hand-off, and talking to the window process.

Nothing here opens a window or reaches the network: the window process is a fake with pipes.
"""
import io
import json
import subprocess
import sys
from urllib.parse import parse_qs, urlsplit

import pytest

from module.hoyo import oauth


def test_the_login_address_is_hoyoverses_page_with_the_providers_settings():
    url = oauth.login_url("google", "en_US", message_id="m1")
    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == oauth.OAUTH_PAGE
    query = parse_qs(parts.query)
    assert query["client_id"] == [oauth.PROVIDERS["google"].client_id]
    assert query["route"] == ["google"] and query["scheme"] == ["about:blank"]
    assert query["callback_method"] == ["deeplink"] and query["lang"] == ["en-us"] and query["message_id"] == ["m1"]
    assert query["response_type"] == ["id_token token"] and "+" not in url  # Spaces as %20, like Fufu's
    assert parse_qs(urlsplit(oauth.login_url("apple")).query)["route"] == ["apple"]
    assert {p.code for p in oauth.PROVIDERS.values()} == {"gl", "ap", "fb", "tw"}
    with pytest.raises(KeyError):
        oauth.login_url("myspace")


@pytest.mark.parametrize("url, token", [
    ("about:blank#token=abc%2Bdef&x=1", "abc+def"),     # Unescaped, but a + stays a +
    ("about:blank?token=t1", "t1"),
    ("about:blank#access=first&token=t2", "t2"),        # `token` wins wherever it is
    ("about:blank#code=c1&state=s", "c1"),              # Otherwise the first value, as Fufu reads it
    ("about:blank#error=access_denied", None),
    ("about:blank#", None),
    ("about:blank", None),                              # Not a hand-off: the window may still be starting
    ("https://account.hoyoverse.com/#token=x", None),
    (None, None),
])
def test_the_token_is_read_from_the_about_blank_hand_off(url, token):
    assert oauth.token_from(url) == token
    assert oauth.is_hand_off(url) == (isinstance(url, str) and url.startswith("about:blank") and len(url) > 11)


class FakeProcess:
    def __init__(self, output=b"", running=False):
        self.stdout, self.stdin = io.BytesIO(output), io.BytesIO()
        self.returncode = None if running else 0
        self.killed = False

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self.killed, self.returncode = True, 1


@pytest.mark.parametrize("output, expected", [
    (b'{"token": "t1"}\n', oauth.Answer(token="t1", code="gl")),
    (b'{"cancelled": true}\n', oauth.Answer()),
    (b'{"error": "timeout"}\n', oauth.Answer(error="timeout")),
    (b"", oauth.Answer()),                              # Closed without a word: as if cancelled
    (b"Traceback ...\n", oauth.Answer(error="unreadable")),
    (b'["t1"]\n', oauth.Answer(error="unreadable")),
])
def test_the_windows_answer_is_read_from_its_last_line(output, expected):
    answer = oauth.read_answer(FakeProcess(output), "google")
    assert answer == expected
    assert answer.cancelled == (not expected.token and not expected.error)


def test_closing_asks_the_window_first_and_then_ends_it(monkeypatch):
    timers = []

    class Timer:
        def __init__(self, delay, work):
            timers.append((delay, work))
            self.daemon = False

        def start(self):
            pass
    monkeypatch.setattr(oauth.threading, "Timer", Timer)
    process = FakeProcess(running=True)
    oauth.close(process)
    assert process.stdin.closed and timers[0][0] == oauth.CLOSE_GRACE
    timers[0][1]()
    assert process.killed
    oauth.close(None)                                   # Nothing open: nothing to do
    finished = FakeProcess()
    oauth.close(finished)
    assert not finished.stdin.closed


def test_the_window_runs_from_the_launcher_when_packaged_and_as_a_module_from_source(monkeypatch):
    args, cwd = oauth.command("apple", "ja_JP")
    assert args[1:] == ["-m", "module.hoyo.oauth_window", "apple", "ja_JP"] and cwd
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Nanafey\Nanafey Launcher.exe")
    assert oauth.command("apple", "ja_JP") == ([r"C:\Nanafey\Nanafey Launcher.exe", "--oauth-window", "apple",
                                                "ja_JP"], None)


def test_launching_starts_a_hidden_process_with_pipes(monkeypatch):
    started = {}

    def popen(args, **options):
        started.update(options, args=args)
        return FakeProcess()
    monkeypatch.setattr(oauth.subprocess, "Popen", popen)
    oauth.launch("google", "zh_CN")
    assert started["args"][-2:] == ["google", "zh_CN"]
    assert started["stdin"] == started["stdout"] == subprocess.PIPE and started["stderr"] == subprocess.DEVNULL
    with pytest.raises(KeyError):
        oauth.launch("myspace")


def test_without_windows_or_the_webview2_runtime_the_dialog_is_told_why(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert oauth.runtime() == "" and oauth.available() == "platform"
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(oauth, "runtime", lambda: "")
    assert oauth.available() == "runtime"
    monkeypatch.setattr(oauth, "runtime", lambda: "158.0.1.0")
    monkeypatch.setattr(oauth, "find_spec", lambda name: None)
    assert oauth.available() == "package"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert oauth.available() == ""


def test_the_window_refuses_an_unknown_provider_without_opening_anything(capsys):
    from module.hoyo import oauth_window
    assert oauth_window.main(["myspace"]) == 2
    assert json.loads(capsys.readouterr().out) == {"error": "provider"}


def test_each_window_gets_its_own_folder_and_old_ones_are_cleared(tmp_path, monkeypatch):
    import os
    import tempfile

    from module.hoyo import oauth_window
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    parent = tmp_path / oauth_window.STORAGE
    stale, recent = parent / "wstale", parent / "wrecent"
    for folder in (stale, recent):
        (folder / "EBWebView").mkdir(parents=True)
        (folder / "EBWebView" / "data").write_bytes(b"x")
    now = 1_000_000.0
    os.utime(stale, (now - oauth_window.STALE_AFTER - 1,) * 2)
    os.utime(recent, (now - 60,) * 2)

    folder = oauth_window._storage_folder(now=now)

    assert os.path.isdir(folder) and os.path.dirname(folder) == str(parent)
    assert not stale.exists()           # A closed window's leftovers
    assert recent.exists()              # Could still be another open window


def test_the_folder_is_removed_once_webview2_lets_go(tmp_path, monkeypatch):
    from module.hoyo import oauth_window
    folder = tmp_path / "w1"
    folder.mkdir()
    real = oauth_window.shutil.rmtree
    tries = []

    def held_at_first(path, ignore_errors=False):
        tries.append(path)
        if len(tries) > 2:
            real(path, ignore_errors=ignore_errors)
    monkeypatch.setattr(oauth_window.shutil, "rmtree", held_at_first)

    assert oauth_window._remove(str(folder), sleep=lambda _s: None) is True
    assert len(tries) == 3 and not folder.exists()


def test_a_folder_that_stays_held_is_given_up_on(tmp_path, monkeypatch):
    from module.hoyo import oauth_window
    folder = tmp_path / "w1"
    folder.mkdir()
    monkeypatch.setattr(oauth_window.shutil, "rmtree", lambda path, ignore_errors=False: None)
    assert oauth_window._remove(str(folder), wait=0.05, sleep=lambda _s: None) is False
