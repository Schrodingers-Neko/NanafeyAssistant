"""Programs that start with the game (PLAN.md, M6; like FufuLauncher's "additional program").

The user lists programs in Settings → 游戏与启动 → 随游戏启动 (`game_companions`). When Nanafey sees the
game start (whoever started it, while Nanafey is open), each enabled program that isn't already running is
started; when the game exits, the ones marked "close with the game" are closed again, and only the
processes Nanafey itself started. Never raises: a program that can't start is logged and skipped.

Nanafey runs elevated (HNAUnlocker needs it), so the programs it starts run elevated too.
"""
from __future__ import annotations

import os
import shlex
import subprocess
from dataclasses import asdict, dataclass

KEY = "game_companions"
MAX_PROGRAMS = 10
EXECUTABLE = (".exe",)
OPENABLE = (".exe", ".bat", ".cmd", ".lnk", ".url")


@dataclass(frozen=True)
class Companion:
    path: str
    enabled: bool = True
    close_with_game: bool = False
    args: str = ""

    @property
    def name(self):
        return os.path.splitext(os.path.basename(self.path))[0] or self.path

    @property
    def closable(self):
        """Only programs started as a process (an .exe) can be closed again; shortcuts and scripts can't."""
        return self.path.lower().endswith(EXECUTABLE)


@dataclass(frozen=True)
class Started:
    companion: Companion
    pid: int | None         # None when opened through the shell (a shortcut, a script)


def load(config) -> tuple[Companion, ...]:
    """The saved list; entries that aren't readable are dropped."""
    raw = config.get_value(KEY) or []
    found = []
    for item in raw if isinstance(raw, list) else ():
        if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not item["path"].strip():
            continue
        found.append(Companion(item["path"].strip(), bool(item.get("enabled", True)),
                               bool(item.get("close_with_game", False)),
                               item.get("args", "") if isinstance(item.get("args", ""), str) else ""))
    return tuple(found[:MAX_PROGRAMS])


def save(config, companions):
    config.set_value(KEY, [asdict(companion) for companion in companions][:MAX_PROGRAMS])


def _same(a, b):
    try:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
    except (TypeError, ValueError):
        return False


def _running_exes(process_iter=None):
    if process_iter is None:
        import psutil
        process_iter = psutil.process_iter
    exes = set()
    for process in process_iter(["exe"]):
        try:
            exe = process.info.get("exe")
        except Exception:
            continue
        if exe:
            exes.add(os.path.normcase(os.path.abspath(exe)))
    return exes


def start(companions, *, popen=subprocess.Popen, open_file=None, process_iter=None, log=None) -> list[Started]:
    """Start every enabled program that isn't running yet. Returns what was started."""
    log = log or _log()
    wanted = [c for c in companions if c.enabled]
    if not wanted:
        return []
    try:
        running = _running_exes(process_iter)
    except Exception as error:  # Can't list processes: start anyway rather than not at all.
        log.warning(f"随游戏启动：无法读取进程列表：{type(error).__name__}")
        running = set()
    started = []
    for companion in wanted:
        path = companion.path
        if not os.path.isfile(path) or not path.lower().endswith(OPENABLE):
            log.warning(f"随游戏启动：找不到程序，已跳过：{companion.name}")
            continue
        if companion.closable and os.path.normcase(os.path.abspath(path)) in running:
            log.info(f"随游戏启动：{companion.name} 已在运行")
            continue
        try:
            if companion.closable:
                arguments = shlex.split(companion.args, posix=False) if companion.args else []
                process = popen([path, *arguments], cwd=os.path.dirname(path) or None,
                                creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
                started.append(Started(companion, process.pid))
            else:
                (open_file or os.startfile)(path)
                started.append(Started(companion, None))
            log.info(f"随游戏启动：已启动 {companion.name}")
        except (OSError, ValueError) as error:
            log.warning(f"随游戏启动：{companion.name} 启动失败：{error}")
    return started


def stop(started, *, process_cls=None, wait=3, log=None) -> list[str]:
    """Close what start() started and is marked "close with the game". Returns the names closed."""
    log = log or _log()
    if process_cls is None:
        import psutil
        process_cls = psutil.Process
    closed = []
    for item in started:
        if item.pid is None or not item.companion.close_with_game:
            continue
        try:
            process = process_cls(item.pid)
            # The PID may have been reused since: only close the program that was started.
            if not process.is_running() or not _same(process.exe(), item.companion.path):
                continue
            process.terminate()
            try:
                process.wait(wait)
            except Exception:
                process.kill()
            closed.append(item.companion.name)
            log.info(f"随游戏启动：游戏已退出，已关闭 {item.companion.name}")
        except Exception as error:  # Gone already, or access denied: nothing more to do.
            log.info(f"随游戏启动：没有关闭 {item.companion.name}（{type(error).__name__}）")
    return closed


def _log():
    from module.logger import log
    return log
