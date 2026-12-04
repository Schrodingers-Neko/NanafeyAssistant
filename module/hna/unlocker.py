"""Launch Nexus Anima through HNAUnlocker.exe (GPL-3.0), a separate program driven by its command line.

HNAUnlocker keeps running after it starts the game to hold the frame rate, field of view and anti-fade
patches, so it is started detached and never waited on. If it is already open, it hands the options to
that window.
"""
import os
import subprocess
import sys
from dataclasses import dataclass

INSTALLED_PATH = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "HNAUnlocker", "HNAUnlocker.exe")
# HNAUnlocker's Inno Setup AppId: the installer records the chosen folder under this uninstall key.
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{B7F4D8C1-6A2E-4C9B-8F13-4E9A2D5C8B71}_is1"
# HNAUnlocker accepts up to 480; 240 covers high-refresh monitors without settings nobody can use.
FPS_RANGE = (10, 240)
DEFAULT_FPS = 60
FOV_RANGE = (-60.0, 60.0)


TIMEOUT_RANGE = (10, 3600)


@dataclass(frozen=True)
class UnlockerOptions:
    fps: int
    fov: float
    anti_fade: bool
    exit_with_game: bool
    headless: bool = False

    @classmethod
    def from_config(cls, config):
        def number(key, default, kind, low, high):
            try:
                value = kind(config.get_value(key, default))
            except (TypeError, ValueError):
                value = default
            return min(max(value, low), high)

        return cls(
            fps=number("hnaunlocker_fps", DEFAULT_FPS, int, *FPS_RANGE),
            fov=number("hnaunlocker_fov", 0.0, float, *FOV_RANGE),
            anti_fade=bool(config.get_value("hnaunlocker_anti_fade", True)),
            exit_with_game=bool(config.get_value("hnaunlocker_exit_with_game", True)),
            headless=bool(config.get_value("hnaunlocker_headless", True)),
        )


# First release with the --launch / --fps / --fov / --anti-fade command line.
MIN_VERSION = (0, 3, 0)
# First release with --headless, --status-file, --timeout, --stop and stable exit codes.
HEADLESS_VERSION = (0, 4, 0)
# First release that attaches to a running game properly: takes over its own leftover patches, forwards
# a second session's values instead of refusing them, reopens access once if it's lost, and has the
# "degraded" state (capabilities: attach-running-game, adopt-leftover-patches, degraded-state).
ATTACH_VERSION = (0, 5, 0)

# HNAUnlocker's stable exit codes (README "Exit codes"); new codes are only ever added.
EXIT_OK, EXIT_REFUSED, EXIT_DEGRADED = 0, 7, 10
EXIT_REASONS = {
    1: "HNAUnlocker 发生意外错误",
    2: "HNAUnlocker 不接受这些启动参数",
    3: "HNAUnlocker 找不到游戏，或无法启动游戏",
    4: "游戏没有在限定时间内出现或加载完成",
    5: "HNAUnlocker 连接、修改或恢复游戏失败",
    6: "当前游戏版本找不到帧率上限，HNAUnlocker 暂不支持",
    7: "已打开的 HNAUnlocker 拒绝了这次请求",
    8: "HNAUnlocker 需要管理员权限",
    9: "没有正在运行的 HNAUnlocker",
    10: "HNAUnlocker 已失去对游戏的访问，正在尝试还原，暂时不接受新设置",
}


def enabled(config) -> bool:
    """Settings → 启用 HNAUnlocker, the master switch."""
    return bool(config.get_value("hnaunlocker_enable", True))


def active(config) -> bool:
    """HNAUnlocker may touch the game: it's turned on and the user confirmed its risks (module.consent)."""
    from module import consent
    return enabled(config) and consent.accepted(config, "hnaunlocker")


def unconfirmed(config) -> bool:
    """Turned on and installed, but the risks aren't confirmed yet: Home asks before it touches the game."""
    return enabled(config) and not active(config) and resolve_path(config) is not None


def exit_reason(code):
    return EXIT_REASONS.get(code, f"HNAUnlocker 异常退出（退出码 {code}）")


def file_version(path):
    """(major, minor, patch) from the executable's version resource, or None when unreadable."""
    if sys.platform != "win32":
        return None
    try:
        import win32api
        info = win32api.GetFileVersionInfo(path, "\\")
        ms, ls = info["FileVersionMS"], info["FileVersionLS"]
        return ms >> 16, ms & 0xFFFF, ls >> 16
    except Exception:
        return None


def supports_command_line(path, version_of=file_version):
    """False only for a readable version older than MIN_VERSION (unknown versions are allowed)."""
    version = version_of(path)
    return version is None or tuple(version) >= MIN_VERSION


def supports_headless(path, version_of=file_version):
    """True only for a readable version that has headless mode: an unknown build gets the 0.3.0 command line."""
    version = version_of(path)
    return version is not None and tuple(version) >= HEADLESS_VERSION


def supports_attach(path, version_of=file_version):
    """True for 0.5.0+, which attaches to a running game safely (see ATTACH_VERSION)."""
    version = version_of(path)
    return version is not None and tuple(version) >= ATTACH_VERSION


def registered_path(read_location=None):
    """HNAUnlocker.exe in the folder its installer recorded, or None."""
    if read_location is None:
        if sys.platform != "win32":
            return None
        read_location = _read_install_location
    location = read_location()
    if not location:
        return None
    return os.path.join(location.strip().strip('"'), "HNAUnlocker.exe")


def _read_install_location():
    return _read_uninstall_entry("InstallLocation")


def _read_uninstall_entry(name):
    """A value of HNAUnlocker's entry in Windows' installed programs, or None."""
    if sys.platform != "win32":
        return None
    import winreg
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, UNINSTALL_KEY, 0, winreg.KEY_READ | view) as key:
                value, _ = winreg.QueryValueEx(key, name)
                if isinstance(value, str) and value.strip():
                    return value
        except OSError:
            continue
    return None


def uninstaller_path(installed, read_entry=None):
    """HNAUnlocker's own uninstaller (Inno Setup's unins000.exe) for the installed copy, or None."""
    entry = (read_entry or _read_uninstall_entry)("UninstallString")
    if entry:
        entry = entry.strip()
        exe = entry[1:entry.index('"', 1)] if entry.startswith('"') and '"' in entry[1:] else entry.split(" /")[0]
        if os.path.isfile(exe):
            return exe
    beside = os.path.join(os.path.dirname(installed), "unins000.exe")
    return beside if os.path.isfile(beside) else None


def installed_path():
    """The installed HNAUnlocker.exe (the folder chosen at install time, else Program Files), or None."""
    for candidate in (registered_path(), INSTALLED_PATH):
        if candidate and os.path.isfile(candidate):
            return os.path.abspath(candidate)
    return None


def resolve_path(config):
    """The HNAUnlocker.exe Nanafey uses: the installed one, or None.

    Only a copy installed by HNAUnlocker's installer is used (in Program Files unless chosen otherwise
    there): it always runs as administrator, so it belongs in a folder only administrators can change.
    `config` is kept for the callers; nothing in it changes the answer any more."""
    return installed_path()


def build_command(unlocker, game_path, options: UnlockerOptions, game_arguments=(), *,
                  status_file=None, timeout=None, attach=False):
    """The command line for HNAUnlocker. With options.headless (0.4.0+) there's no window or tray icon,
    it always exits with the game (so --exit-with-game is left out), and it reports to status_file.
    attach: patch the game that's already running from game_path instead of starting it (0.5.0+)."""
    command = [unlocker]
    if options.headless:
        command.append("--headless")
    command += ["--attach" if attach else "--launch", "--game", game_path,
                "--fps", str(options.fps),
                "--fov", f"{options.fov:g}",
                "--anti-fade", "on" if options.anti_fade else "off"]
    if options.headless:
        if status_file:
            command += ["--status-file", status_file]
        if timeout is not None:
            command += ["--timeout", str(int(min(max(timeout, TIMEOUT_RANGE[0]), TIMEOUT_RANGE[1])))]
    else:
        command += ["--exit-with-game", "on" if options.exit_with_game else "off", "--minimized"]
    if game_arguments:
        command += ["--", *game_arguments]
    return command


def launch(unlocker, game_path, options: UnlockerOptions, game_arguments=(), popen=subprocess.Popen, **extra):
    """Start HNAUnlocker detached. Returns the Popen object; raises OSError if it cannot start."""
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    return popen(build_command(unlocker, game_path, options, game_arguments, **extra),
                 cwd=os.path.dirname(unlocker), creationflags=flags, close_fds=True,
                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ── Status file (written by headless HNAUnlocker: format 1 by 0.4.0, format 2 by 0.5.0+) ─────
# Format 2 adds the non-final "degraded" state (patches still in the game, restore being retried),
# `leftover` / `adopted` lists, `restoreComplete`, and a structured error (code, cause, win32, ...).

STATUS_FORMAT = 2
STATUS_FORMATS = (1, 2)
FEATURE_NAMES = {"frameCap": "帧率上限", "fov": "视场角", "antiFade": "反虚化"}


def status_file_path():
    """Where background (headless) sessions write their status; each launch starts it afresh."""
    from utils import paths
    return os.path.join(paths.cache_dir(), "HNAUnlocker", "status.json")


def stopped_reason(status):
    """Why a finished session ended badly, or None when it's still running or ended normally."""
    if not isinstance(status, dict) or not status.get("final") or status.get("exitCode") in (None, EXIT_OK):
        return None
    error = status.get("error") if isinstance(status.get("error"), dict) else {}
    return error.get("message") or status.get("message") or exit_reason(status.get("exitCode"))


def game_running(process_iter=None):
    """True when the game's process exists (any session), False when not, None when it can't be told."""
    from . import GAME_EXE
    try:
        if process_iter is None:
            import psutil
            process_iter = psutil.process_iter
        return any((p.info.get("name") or "").lower() == GAME_EXE.lower() for p in process_iter(attrs=["name"]))
    except Exception:
        return None


def read_status(path):
    """The latest status snapshot as a dict, or None while it's missing, half-written or another format."""
    import json
    try:
        with open(path, "r", encoding="utf-8") as stream:
            status = json.load(stream)
    except (OSError, ValueError):
        return None
    if not isinstance(status, dict) or status.get("format") not in STATUS_FORMATS or status.get("app") != "HNAUnlocker":
        return None
    return status


def leftover_text(status):
    """"反虚化、视场角" for the patches a session couldn't remove from the running game, or ""."""
    leftover = status.get("leftover") if isinstance(status, dict) else None
    if not isinstance(leftover, list):
        return ""
    return "、".join(FEATURE_NAMES.get(name, str(name)) for name in leftover)


def trouble(status):
    """("degraded" | "stopped", reason) when a session is in trouble, else None.

    "degraded": it lost access to the game and is retrying the restore; its patches may still be in the
    game. "stopped": it ended with an error (final, non-zero exit).
    """
    if not isinstance(status, dict):
        return None
    error = status.get("error") if isinstance(status.get("error"), dict) else {}
    reason = error.get("message") or status.get("message") or ""
    leftover = leftover_text(status)
    if leftover:
        reason += f"（仍留在游戏中：{leftover}）"
    if status.get("state") == "degraded" and not status.get("final"):
        return "degraded", reason or exit_reason(EXIT_DEGRADED)
    stopped = stopped_reason(status)
    if stopped is None:
        return None
    return "stopped", (stopped + (f"（仍留在游戏中：{leftover}）" if leftover else ""))


def _feature(status, name, label, unit=""):
    feature = status.get(name) if isinstance(status.get(name), dict) else {}
    state = feature.get("status")
    if state == "off":
        return None
    if state == "unavailable":
        return f"{label}不可用（{feature.get('error') or '当前游戏版本不支持'}）"
    if state == "active":
        applied = feature.get("applied")
        if isinstance(applied, bool):
            return label
        return f"{label} {applied:g}{unit}" if isinstance(applied, (int, float)) else label
    return f"{label}等待中"


def summarize_status(status):
    """(outcome, text) for logging: outcome is "applied", "failed" or "pending"."""
    error = status.get("error") if isinstance(status.get("error"), dict) else None
    state = status.get("state")
    if error or state == "error" or (status.get("final") and status.get("exitCode") not in (None, EXIT_OK)):
        message = (error or {}).get("message") or exit_reason(status.get("exitCode"))
        return "failed", message
    if state == "applied":
        fps = status.get("fps") if isinstance(status.get("fps"), dict) else {}
        parts = [f"帧率上限 {fps.get('applied')}"]
        parts += [p for p in (_feature(status, "fov", "视场角", "°"), _feature(status, "antiFade", "反虚化")) if p]
        return "applied", "、".join(parts)
    return "pending", status.get("message") or state or ""


# ── Live changes (HNAUnlocker forwards these to the instance that's running) ────────────────────

LIVE_KEYS = frozenset({"hnaunlocker_fps", "hnaunlocker_fov", "hnaunlocker_anti_fade"})
LIVE_TIMEOUT = 15  # Seconds to wait for the running instance's answer.


def live_command(unlocker, options: UnlockerOptions):
    """Only the values a running session accepts (window or headless): no --launch, nothing else."""
    return [unlocker, "--fps", str(options.fps), "--fov", f"{options.fov:g}",
            "--anti-fade", "on" if options.anti_fade else "off"]


def apply_live(unlocker, options: UnlockerOptions, *, running, run=subprocess.run, version_of=file_version):
    """Send new values to the HNAUnlocker that's running. Returns (status, exit code or None).

    status: "applied", "not_running", "unknown" (can't tell if it runs), "unsupported" (too old),
    "timeout", "failed" (it answered with an error; see the exit code) or "unreachable" (couldn't run it).
    Never starts HNAUnlocker: with nothing running the same command would open a new window, so the
    values simply take effect at the next launch. Never raises.
    """
    try:
        if not running():
            return "not_running", None
    except Exception:
        return "unknown", None
    if not supports_command_line(unlocker, version_of):
        return "unsupported", None
    try:
        result = run(live_command(unlocker, options), timeout=LIVE_TIMEOUT,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return "timeout", None
    except OSError:
        return "unreachable", None
    if result.returncode == EXIT_OK:
        return "applied", EXIT_OK
    if result.returncode == EXIT_DEGRADED:
        return "degraded", EXIT_DEGRADED
    return "failed", result.returncode


STOP_TIMEOUT = 60      # Restoring every patch can take a moment; HNAUnlocker answers once it's done.
EXIT_RESTORE_FAILED, EXIT_NOT_RUNNING = 5, 9


def stop_session(unlocker, *, run=subprocess.run, version_of=file_version):
    """Ask the running HNAUnlocker to restore the game and exit (`--stop`, 0.4.0+). The game keeps running.

    Returns (status, exit code or None): "stopped" (restored and closed), "restore_failed" (it closed but
    some patches may remain in the game), "not_running", "unsupported" (too old for --stop), "timeout",
    "failed" (any other answer; see the exit code) or "unreachable" (couldn't run it). Never raises.
    Never force-closes HNAUnlocker: that would skip the restore and leave the patches in the game.
    """
    if not supports_headless(unlocker, version_of):
        return "unsupported", None
    try:
        result = run([unlocker, "--stop"], timeout=STOP_TIMEOUT,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return "timeout", None
    except OSError:
        return "unreachable", None
    code = result.returncode
    if code == EXIT_OK:
        return "stopped", code
    if code == EXIT_RESTORE_FAILED:
        return "restore_failed", code
    if code == EXIT_NOT_RUNNING:
        return "not_running", code
    return "failed", code
