"""What an installed client records about itself, and what its files should be.

HoYoPlay keeps an install's state next to the game: `config.ini` ([General] game_version and
plugin_<id>_version) and `pkg_version` (one JSON line per file of the base build: remoteName, md5, fileSize).
The expected state of the files is the base build overlaid with each plugin's validation list: plugins
replace some base files after install (PLAN.md, M4).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

from .api import Plugin
from .manifest import Asset

MAX_PKG_VERSION_BYTES = 16 * 1024 * 1024


@dataclass(frozen=True)
class InstallState:
    folder: str
    version: str = ""
    plugins: dict = field(default_factory=dict)        # plugin id -> version
    pkg_version: dict = field(default_factory=dict)    # path -> (md5, size)


@dataclass(frozen=True)
class Expected:
    path: str
    md5: str
    size: int
    source: str            # "base" or "plugin:<id>"


def _config(folder):
    values, section = {}, ""
    try:
        with open(os.path.join(folder, "config.ini"), encoding="utf-8-sig", errors="replace") as stream:
            for raw in stream:
                line = raw.strip()
                if line.startswith("[") and line.endswith("]"):
                    section = line[1:-1].strip().lower()
                elif section == "general" and "=" in line:
                    key, _, value = line.partition("=")
                    values[key.strip()] = value.strip()
    except OSError:
        pass
    return values


def _pkg_version(folder):
    entries = {}
    path = os.path.join(folder, "pkg_version")
    try:
        if os.path.getsize(path) > MAX_PKG_VERSION_BYTES:
            return entries
        with open(path, encoding="utf-8", errors="replace") as stream:
            for line in stream:
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                    entries[str(item["remoteName"]).replace("\\", "/")] = (str(item.get("md5", "")).lower(),
                                                                            int(item.get("fileSize", 0)))
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        pass
    return entries


def read_state(game_folder) -> InstallState:
    """The install's own records; missing or unreadable files just leave fields empty."""
    config = _config(game_folder)
    plugins = {key[len("plugin_"):-len("_version")]: value for key, value in config.items()
               if key.startswith("plugin_") and key.endswith("_version")}
    return InstallState(game_folder, config.get("game_version", ""), plugins, _pkg_version(game_folder))


def expected_files(assets: tuple[Asset, ...], plugins: tuple[Plugin, ...] = ()) -> dict:
    """{path: Expected} for the base build with every plugin's files on top (later plugins win)."""
    expected = {asset.name: Expected(asset.name, asset.md5, asset.size, "base")
                for asset in assets if not asset.is_directory}
    for plugin in plugins:
        for item in plugin.files:
            expected[item.path] = Expected(item.path, item.md5, item.size, f"plugin:{plugin.plugin_id}")
    return expected
