"""Launch Nexus Anima through HNAUnlocker.exe (GPL-3.0), a separate program driven by its command line.

HNAUnlocker keeps running after it starts the game to hold the frame rate, field of view and anti-fade
patches, so it is started detached and never waited on. If it is already open, it hands the options to
that window.
"""
import os
import subprocess
import sys
from dataclasses import dataclass

BUNDLED_PATH = os.path.join("3rdparty", "HNAUnlocker", "HNAUnlocker.exe")
INSTALLED_PATH = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "HNAUnlocker", "HNAUnlocker.exe")
FPS_RANGE = (10, 480)
FOV_RANGE = (-60.0, 60.0)


@dataclass(frozen=True)
class UnlockerOptions:
    fps: int
    fov: float
    anti_fade: bool
    exit_with_game: bool

    @classmethod
    def from_config(cls, config):
        def number(key, default, kind, low, high):
            try:
                value = kind(config.get_value(key, default))
            except (TypeError, ValueError):
                value = default
            return min(max(value, low), high)

        return cls(
            fps=number("hnaunlocker_fps", 120, int, *FPS_RANGE),
            fov=number("hnaunlocker_fov", 0.0, float, *FOV_RANGE),
            anti_fade=bool(config.get_value("hnaunlocker_anti_fade", True)),
            exit_with_game=bool(config.get_value("hnaunlocker_exit_with_game", True)),
        )


# First release with the --launch / --fps / --fov / --anti-fade command line.
MIN_VERSION = (0, 3, 0)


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


def resolve_path(config):
    """The configured HNAUnlocker.exe, else the bundled copy, else an installed one. None if none exists."""
    configured = config.get_value("hnaunlocker_path") or ""
    for candidate in (configured, BUNDLED_PATH, INSTALLED_PATH):
        if candidate and os.path.isfile(candidate):
            return os.path.abspath(candidate)
    return None


def build_command(unlocker, game_path, options: UnlockerOptions, game_arguments=()):
    command = [unlocker, "--launch", "--game", game_path,
               "--fps", str(options.fps),
               "--fov", f"{options.fov:g}",
               "--anti-fade", "on" if options.anti_fade else "off",
               "--exit-with-game", "on" if options.exit_with_game else "off",
               "--minimized"]
    if game_arguments:
        command += ["--", *game_arguments]
    return command


def launch(unlocker, game_path, options: UnlockerOptions, game_arguments=(), popen=subprocess.Popen):
    """Start HNAUnlocker detached. Returns the Popen object; raises OSError if it cannot start."""
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    return popen(build_command(unlocker, game_path, options, game_arguments),
                 cwd=os.path.dirname(unlocker), creationflags=flags, close_fds=True)
