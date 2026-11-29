"""Find installed Nexus Anima clients from read-only launcher and uninstall metadata.

Ported from HNAUnlocker's GameInstallationDiscovery (GPL-3.0). Every system read goes through a
replaceable function so tests never touch the live registry or installed clients.
"""
import ntpath
import os
import sys
from typing import Callable, Iterable

from . import DEFAULT_GAME_PATH, GAME_EXE

MAX_HYP_VERSIONS = 32
MAX_UNINSTALL_ENTRIES = 1024
MAX_PATH_LENGTH = 32767
MAX_CONFIG_BYTES = 64 * 1024
UNINSTALL_ROOT = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
RECOGNIZED_NAMES = frozenset(name.casefold() for name in (
    "Nexus Anima", "Honkai: Nexus Anima", "Honkai Nexus Anima", "崩坏：因缘精灵", "崩壞：因緣精靈",
))
HKCU, HKLM = "HKCU", "HKLM"
VIEW_64, VIEW_32 = 64, 32
BUSINESSES = ("abc_cn", "abc_global")

ReadSubKeys = Callable[[str, int, str], Iterable[str]]
ReadString = Callable[[str, int, str, str], "str | None"]


def local_path(value):
    """Return an absolute local drive path, or None for anything else (UNC, relative, control chars...)."""
    if not isinstance(value, str) or not value.strip() or len(value) >= MAX_PATH_LENGTH:
        return None
    path = value.strip()
    if len(path) >= 2 and path[0] == '"' and path[-1] == '"':
        path = path[1:-1]
    if (len(path) < 3 or not path[0].isascii() or not path[0].isalpha() or path[1] != ":"
            or path[2] not in "\\/" or ":" in path[2:]
            or any(ord(ch) < 32 or ch in '<>"|?*' for ch in path)):
        return None
    full = ntpath.normpath(path)
    return full if len(full) < MAX_PATH_LENGTH - 14 else None


def launcher_directory(lines):
    """game_install_path from the [launcher] section of the launcher's config.ini, if consistent."""
    if lines is None:
        return None
    size = 0
    in_launcher = False
    directory = None
    for raw in lines:
        size += len((raw or "").encode("utf-8")) + 2
        if size > MAX_CONFIG_BYTES:
            return None
        line = (raw or "").strip().lstrip("﻿").strip()
        if not line or line[0] in ";#":
            continue
        if line.startswith("["):
            in_launcher = line.lower() == "[launcher]"
            continue
        key, sep, value = line.partition("=")
        if not in_launcher or not sep or key.strip().lower() != "game_install_path":
            continue
        found = local_path(value)
        if found is None or (directory is not None and directory.lower() != found.lower()):
            return None
        directory = found
    return directory


def _children(read: ReadSubKeys, hive, view, path, limit):
    children = []
    try:
        for child in read(hive, view, path) or ():
            if limit == 0:
                break
            limit -= 1
            if child and child.strip() and len(child) <= 255 and not any(c in child for c in "\\/\0"):
                children.append(child)
    except Exception:
        pass
    return children


def _hyp_installs(read_subkeys, read_value):
    r"""(business id, raw GameInstallPath) from HoYoPlay's records, for the full launcher
    (HYP\<version>\<business>) and the single-game standalone one
    (HYP\standalone\<version>\<business>\<launcher id>\<business>, used by Nexus Anima's beta)."""
    for vendor in ("miHoYo", "Cognosphere"):
        root = rf"Software\{vendor}\HYP"
        for version in _children(read_subkeys, HKCU, VIEW_64, root, MAX_HYP_VERSIONS):
            for business in BUSINESSES:
                yield business, read_value(HKCU, VIEW_64, "\\".join((root, version, business)), "GameInstallPath")
        standalone = rf"{root}\standalone"
        for version in _children(read_subkeys, HKCU, VIEW_64, standalone, MAX_HYP_VERSIONS):
            for business in BUSINESSES:
                base = "\\".join((standalone, version, business))
                for launcher in _children(read_subkeys, HKCU, VIEW_64, base, MAX_HYP_VERSIONS):
                    yield business, read_value(HKCU, VIEW_64, "\\".join((base, launcher, business)), "GameInstallPath")


def find_installed(read_subkeys: ReadSubKeys, read_string: ReadString, file_exists: Callable[[str], bool],
                   read_lines: Callable[[str], "list[str] | None"]) -> list[str]:
    found = {}

    def value(hive, view, path, name):
        try:
            return read_string(hive, view, path, name)
        except Exception:
            return None

    def add_executable(path):
        executable = local_path(path)
        if executable is None or ntpath.basename(executable).lower() != GAME_EXE.lower():
            return
        try:
            if file_exists(executable):
                found.setdefault(executable.lower(), executable)
        except Exception:
            pass

    def add_directory(raw, legacy):
        directory = local_path(raw)
        if directory is None:
            return
        if legacy and ntpath.basename(directory).lower() == GAME_EXE.lower():
            add_executable(directory)
            return
        add_executable(ntpath.join(directory, GAME_EXE))
        if not legacy:
            return
        try:
            installed = launcher_directory(read_lines(ntpath.join(directory, "config.ini")))
            if installed is not None:
                add_executable(ntpath.join(installed, GAME_EXE))
        except Exception:
            pass

    for _, raw in _hyp_installs(read_subkeys, value):
        add_directory(raw, legacy=False)

    add_executable(DEFAULT_GAME_PATH)

    for hive in (HKCU, HKLM):
        for view in (VIEW_64, VIEW_32):
            for entry in _children(read_subkeys, hive, view, UNINSTALL_ROOT, MAX_UNINSTALL_ENTRIES):
                path = rf"{UNINSTALL_ROOT}\{entry}"
                name = value(hive, view, path, "DisplayName")
                if not isinstance(name, str) or name.strip().casefold() not in RECOGNIZED_NAMES:
                    continue
                add_directory(value(hive, view, path, "InstallLocation"), legacy=True)
                add_directory(value(hive, view, path, "InstallPath"), legacy=True)
    return sorted(found.values(), key=str.lower)


def find_businesses(read_subkeys: ReadSubKeys, read_string: ReadString) -> dict:
    """{normalised game folder: HoYoPlay business id} for every Nexus Anima client HoYoPlay installed."""
    def value(hive, view, path, name):
        try:
            return read_string(hive, view, path, name)
        except Exception:
            return None

    found = {}
    for business, raw in _hyp_installs(read_subkeys, value):
        folder = local_path(raw)
        if folder is not None:
            found.setdefault(ntpath.normcase(folder), business)
    return found


def _registry(hive, view):
    import winreg
    access = winreg.KEY_READ | (winreg.KEY_WOW64_64KEY if view == VIEW_64 else winreg.KEY_WOW64_32KEY)
    root = winreg.HKEY_CURRENT_USER if hive == HKCU else winreg.HKEY_LOCAL_MACHINE
    return winreg, root, access


def _read_subkeys(hive, view, path):
    winreg, root, access = _registry(hive, view)
    with winreg.OpenKey(root, path, 0, access) as key:
        count = winreg.QueryInfoKey(key)[0]
        limit = MAX_HYP_VERSIONS if path.lower().endswith(r"\hyp") else MAX_UNINSTALL_ENTRIES
        if count > limit:
            return []
        return [winreg.EnumKey(key, i) for i in range(count)]


def _read_string(hive, view, path, name):
    winreg, root, access = _registry(hive, view)
    with winreg.OpenKey(root, path, 0, access) as key:
        data, kind = winreg.QueryValueEx(key, name)
    return data if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) else None


def _read_lines(path):
    if not os.path.isfile(path) or os.path.getsize(path) > MAX_CONFIG_BYTES:
        return None
    with open(path, encoding="utf-8-sig", errors="replace") as stream:
        return stream.read().splitlines()


def installed_businesses() -> dict:
    """{normalised game folder: "abc_cn" | "abc_global"} from HoYoPlay's records. Empty off Windows."""
    if sys.platform != "win32":
        return {}
    return find_businesses(_read_subkeys, _read_string)


def installed_clients() -> list[str]:
    """NexusAnima.exe paths found on this machine. Empty off Windows."""
    if sys.platform != "win32":
        return []
    return find_installed(_read_subkeys, _read_string, os.path.isfile, _read_lines)
