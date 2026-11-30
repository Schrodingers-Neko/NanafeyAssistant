"""The game's process, whoever started it: find it, and end it. No Qt; never raises."""
from __future__ import annotations

import time
from dataclasses import dataclass

from . import GAME_EXE

UNLOCKER_EXE = "HNAUnlocker.exe"
LIVE = True           # Tests switch this off: then nothing reads or ends a real game that happens to run.
CLOSE_WAIT = 10       # Seconds to let the game close itself before it's ended by force.


@dataclass(frozen=True)
class Scan:
    game_pid: int | None = None     # The newest game process, or None
    unlocker: bool = False          # Some HNAUnlocker process is running
    known: bool = True              # False when the process list couldn't be read


def _iter(process_iter):
    if process_iter is None:
        import psutil
        process_iter = psutil.process_iter
    return process_iter(attrs=["name", "pid", "create_time"])


def scan(process_iter=None) -> Scan:
    """One pass over the process list for both the game and HNAUnlocker."""
    if process_iter is None and not LIVE:
        return Scan(known=False)
    try:
        games, unlocker = [], False
        for process in _iter(process_iter):
            name = (process.info.get("name") or "").lower()
            if name == GAME_EXE.lower():
                games.append((process.info.get("create_time") or 0, process.info.get("pid")))
            elif name == UNLOCKER_EXE.lower():
                unlocker = True
        return Scan(max(games)[1] if games else None, unlocker)
    except Exception:
        return Scan(known=False)


def executable(pid):
    """The running game's own path (it may differ from the configured one), or None."""
    try:
        import psutil
        return psutil.Process(pid).exe() or None
    except Exception:
        return None


def _game_processes():
    import psutil
    found = []
    for process in psutil.process_iter(attrs=["name"]):
        if (process.info.get("name") or "").lower() == GAME_EXE.lower():
            found.append(process)
    return found


def _post_close(pids):
    """Ask each top-level window of these processes to close, the way its close button would."""
    try:
        import win32con
        import win32gui
        import win32process
    except ImportError:
        return 0
    asked = []

    def visit(hwnd, _):
        try:
            if win32gui.IsWindowVisible(hwnd) and win32process.GetWindowThreadProcessId(hwnd)[1] in pids:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                asked.append(hwnd)
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(visit, None)
    except Exception:
        pass
    return len(asked)


def close_game(wait=CLOSE_WAIT, *, processes=None, post_close=_post_close, wait_procs=None) -> str:
    """End the game: ask its window to close, then end the process if it's still there after `wait` seconds.

    Returns "not_running", "closed" (it closed by itself), "ended" (it had to be ended) or "failed".
    HNAUnlocker in background mode exits with the game and restores what it changed.
    """
    if processes is None and not LIVE:
        return "not_running"
    try:
        import psutil
        processes = _game_processes() if processes is None else processes
        if not processes:
            return "not_running"
        wait_procs = wait_procs or psutil.wait_procs
        if post_close({p.pid for p in processes}):
            _gone, alive = wait_procs(processes, timeout=wait)
        else:
            alive = processes
        if not alive:
            return "closed"
        for process in alive:
            try:
                process.terminate()
            except Exception:
                pass
        _gone, alive = wait_procs(alive, timeout=5)
        for process in alive:
            try:
                process.kill()
            except Exception:
                pass
        _gone, alive = wait_procs(alive, timeout=3) if alive else ((), ())
        return "failed" if alive else "ended"
    except Exception:
        return "failed"


def wait_until_gone(pid, timeout, *, clock=time.monotonic, sleep=time.sleep):
    """True once the process has exited (used after cancelling a launch)."""
    try:
        import psutil
    except ImportError:
        return False
    deadline = clock() + timeout
    while clock() < deadline:
        if not psutil.pid_exists(pid):
            return True
        sleep(0.5)
    return not psutil.pid_exists(pid)
