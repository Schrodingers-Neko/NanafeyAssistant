"""Apply HNAUnlocker to a game that's already running (PLAN.md, M2 / attach).

The game may have been opened by the official launcher, opened before Nanafey, or left alone after an
HNAUnlocker session ended. HNAUnlocker 0.5.0+ attaches to it (`--headless --attach`), takes over its own
leftover patches, and forwards a second request to the session that's already attached. No Qt; the
window runs this on a worker thread, scheduled runs call it directly. Never raises.

Automatic attaching happens at most once per game process, and never for a game process an earlier
HNAUnlocker session already handled (its status file names that PID): after a failure the user gets
a button rather than an automatic retry that could fight the game's protection in a loop.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass

from . import process as game_process
from . import unlocker

AUTO_SETTING = "hnaunlocker_auto_attach"
ENABLED = True         # Tests switch this off so nothing can touch a real game that happens to be running.
ATTACH_TIMEOUT = 120   # HNAUnlocker's own --timeout: how long it waits for a still-loading game
WAIT = 90              # How long the caller waits for an outcome before calling it "pending"


@dataclass(frozen=True)
class AttachResult:
    outcome: str       # "applied", "failed", "pending", "disabled", "not_installed", "unsupported", "not_running"
    text: str = ""


def handled(pid, status=None) -> bool:
    """True when an HNAUnlocker session already worked on this game process (successfully or not)."""
    if pid is None:
        return False
    status = unlocker.read_status(unlocker.status_file_path()) if status is None else status
    return isinstance(status, dict) and status.get("gamePid") == pid


def should_auto_attach(config, scan: game_process.Scan, *, attempted=(), status=None) -> bool:
    if not ENABLED:
        return False
    if not (config.get_value("hnaunlocker_enable", True) and config.get_value(AUTO_SETTING, True)):
        return False
    if scan.game_pid is None or scan.unlocker or not scan.known or scan.game_pid in attempted:
        return False
    return not handled(scan.game_pid, status)


def attach(config, pid=None, *, wait=WAIT, popen=None, version_of=unlocker.file_version,
           clock=time.monotonic, sleep=time.sleep) -> AttachResult:
    """Start HNAUnlocker attached to the running game and wait (up to `wait` s) for what it applied."""
    if not ENABLED or not config.get_value("hnaunlocker_enable", True):
        return AttachResult("disabled")
    path = unlocker.resolve_path(config)
    if path is None:
        return AttachResult("not_installed")
    if not unlocker.supports_attach(path, version_of):
        return AttachResult("unsupported")
    if pid is None:
        pid = game_process.scan().game_pid
        if pid is None:
            return AttachResult("not_running")
    game_path = game_process.executable(pid) or config.get_value("game_path") or ""
    options = unlocker.UnlockerOptions.from_config(config)
    from dataclasses import replace
    options = replace(options, headless=True)
    status_file = unlocker.status_file_path()
    os.makedirs(os.path.dirname(status_file), exist_ok=True)
    try:
        os.remove(status_file)  # Only this session's answers count.
    except OSError:
        pass
    extra = {"popen": popen} if popen is not None else {}
    try:
        process = unlocker.launch(path, game_path, options, status_file=status_file, timeout=ATTACH_TIMEOUT,
                                  attach=True, **extra)
    except OSError as error:
        return AttachResult("failed", f"无法启动 HNAUnlocker：{error}")
    return _outcome(process, status_file, wait, clock, sleep)


def _outcome(process, status_file, wait, clock, sleep) -> AttachResult:
    deadline = clock() + wait
    text = ""
    while True:
        status = unlocker.read_status(status_file)
        if status is not None:
            outcome, text = unlocker.summarize_status(status)
            if outcome != "pending" or status.get("final"):
                return AttachResult(outcome if outcome != "pending" else "failed", text)
        try:
            code = process.poll()
        except Exception:
            code = None
        if code is not None and unlocker.read_status(status_file) is None:
            if code == unlocker.EXIT_OK:
                # 0.5.0 forwarded the values to a session that was already attached.
                return AttachResult("applied", "已交给正在运行的 HNAUnlocker")
            return AttachResult("failed", f"{unlocker.exit_reason(code)}（退出码 {code}）")
        if clock() >= deadline:
            return AttachResult("pending", text)
        sleep(1)
