"""Nexus Anima's two servers (CN on miHoYo, global on HoYoverse) and which one a client belongs to.

Settings → Game → "Server" (`game_server`): "auto" follows the selected client, "cn" / "global" force
one (for news from the other region, or before any client is installed). Everything server-specific
reads it from here: Home's HoYoPlay content, the client's registry key, and downloads (M4).
"""
from __future__ import annotations

import ntpath
from dataclasses import dataclass

from . import GAME_EXE


@dataclass(frozen=True)
class Server:
    id: str             # "cn" | "global"
    biz: str            # HoYoPlay business id
    hyp_api: str        # HoYoPlay launcher API
    launcher_id: str
    game_id: str
    sophon_api: str     # Chunk downloads (M4)
    registry_path: str  # HKCU key the client keeps its settings and login under


CN = Server(
    "cn", "abc_cn", "https://hyp-api.mihoyo.com/hyp/hyp-connect/api", "43JGi7muvL", "b1Sa67ugM6",
    "https://downloader-api.mihoyo.com/downloader/sophon_chunk/api", r"Software\miHoYo\ABC")
# Global ids from HoYoverse's HoYoPlay launcher (pre-registration as of 2026-11-29); the registry key
# follows HoYoverse's naming for its other games and is unconfirmed until a global client exists.
GLOBAL = Server(
    "global", "abc_global", "https://sg-hyp-api.hoyoverse.com/hyp/hyp-connect/api", "VYTpXlbWo8", "yneO4yGc4x",
    "https://sg-downloader-api.hoyoverse.com/downloader/sophon_chunk/api", r"Software\Cognosphere\ABC")
SERVERS = {server.id: server for server in (CN, GLOBAL)}
_BY_BIZ = {server.biz: server for server in SERVERS.values()}
# `cps` in the game folder's config.ini: "mihoyo" on the CN client; HoYoverse clients of other games use
# "hoyoverse". Anything else is treated as unknown rather than guessed.
_BY_CPS = {"mihoyo": CN, "hoyoverse": GLOBAL}
SETTING = "game_server"
SETTING_VALUES = ("auto", "cn", "global")

# UI language (gettext locale) → HoYoPlay language code.
_LANGUAGES = {"zh_CN": "zh-cn", "zh_TW": "zh-tw", "en_US": "en-us", "ja_JP": "ja-jp", "ko_KR": "ko-kr"}


def content_language(ui_language) -> str:
    """HoYoPlay's code for the UI language; Chinese for anything it doesn't know."""
    return _LANGUAGES.get(ui_language or "", "zh-cn")


def _cps(lines):
    """`cps` from the [General] section of a game folder's config.ini, lower-cased, or ""."""
    section = ""
    for raw in lines or ():
        line = (raw or "").strip().lstrip("﻿")
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
        elif section == "general" and "=" in line:
            key, _, value = line.partition("=")
            if key.strip().lower() == "cps":
                return value.strip().lower()
    return ""


def detect(game_path, *, installed=None, read_lines=None) -> Server | None:
    """The server of the client at game_path, or None when it can't be told.

    installed: {normalised game folder: HoYoPlay business id}, from discovery.installed_businesses().
    Checked first, since HoYoPlay recorded which game it installed there; then the folder's config.ini.
    """
    if not game_path or ntpath.basename(game_path).lower() != GAME_EXE.lower():
        return None
    folder = ntpath.normcase(ntpath.normpath(ntpath.dirname(game_path)))
    if installed is None:
        from .discovery import installed_businesses
        installed = installed_businesses()
    server = _BY_BIZ.get(installed.get(folder, ""))
    if server is not None:
        return server
    if read_lines is None:
        from .discovery import _read_lines as read_lines
    try:
        return _BY_CPS.get(_cps(read_lines(ntpath.join(ntpath.dirname(game_path), "config.ini"))))
    except Exception:
        return None


def resolve(config=None, *, detector=detect) -> Server:
    """The server everything should use: the setting, or the selected client's in "auto" (CN if unknown)."""
    if config is None:
        from module.config import cfg as config
    choice = config.get_value(SETTING, "auto")
    if choice in SERVERS:
        return SERVERS[choice]
    try:
        return detector(config.get_value("game_path") or "") or CN
    except Exception:
        return CN


def detected_label(config=None):
    """For the settings card: which server "auto" currently means, or None when it can't be told."""
    if config is None:
        from module.config import cfg as config
    try:
        return detect(config.get_value("game_path") or "")
    except Exception:
        return None

