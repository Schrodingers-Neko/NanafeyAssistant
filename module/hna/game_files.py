"""The selected client's files: check for updates, verify, repair, update and pre-download (PLAN.md, M4).

Joins the Sophon library to the app's settings: which folder (`game_path`), which server
(`game_server`), and what the installed version was built from. No Qt; the UI and the unattended
task run these on a worker thread and pass `progress` / `cancelled`.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
from contextlib import contextmanager
from dataclasses import dataclass, replace

from . import GAME_EXE, servers
from .sophon import api, local, manifest, repair, update, verify

CACHE = ".nanafey-chunks"

# Download settings (Settings → 游戏 → 游戏文件).
THREADS_KEY = "download_threads"
SPEED_KEY = "download_speed_limit"     # MB/s; 0 = no limit
CACHE_KEY = "download_cache_dir"       # "" = CACHE inside the game folder
THREADS_RANGE = (1, 32)
DEFAULT_THREADS = 8
SPEED_RANGE = (0, 1000)


@dataclass(frozen=True)
class DownloadSettings:
    workers: int = DEFAULT_THREADS
    limit: int = 0          # Bytes per second; 0 = no limit
    cache_root: str = ""    # A folder of the user's choosing, or "" for the game folder


def _number(config, key, default, low, high):
    try:
        value = int(config.get_value(key))
    except (TypeError, ValueError, OverflowError):
        return default
    return max(low, min(high, value))


def download_settings(config) -> DownloadSettings:
    """The user's download settings; anything unreadable falls back to the default."""
    root = config.get_value(CACHE_KEY) or ""
    root = root.strip() if isinstance(root, str) else ""
    if root and not os.path.isabs(root):
        root = ""
    return DownloadSettings(_number(config, THREADS_KEY, DEFAULT_THREADS, *THREADS_RANGE),
                            _number(config, SPEED_KEY, 0, *SPEED_RANGE) * 1024 * 1024, root)


class Busy(RuntimeError):
    """The game or HNAUnlocker is running, so files can't be replaced now. args[0] is the reason code."""


def game_folder(config) -> str | None:
    """The folder of the selected client, or None when no client is set or it isn't there."""
    path = config.get_value("game_path") or ""
    if os.path.basename(path).lower() != GAME_EXE.lower() or not os.path.isfile(path):
        return None
    return os.path.dirname(path)


def _folder_key(folder):
    return hashlib.md5(os.path.normcase(os.path.abspath(folder)).encode("utf-8")).hexdigest()[:16]


def cache_folder(folder, root=""):
    """Downloaded chunks wait here until an update or repair has used them: in the game folder, or under
    the folder the user chose (one subfolder per game folder, so two clients never share chunks)."""
    if root:
        return os.path.join(root, f"nanafey-chunks-{_folder_key(folder)}")
    return os.path.join(folder, CACHE)


def _cache_for(folder, settings: DownloadSettings):
    """The cache to use now: the chosen one when it can be created, else the game folder's (logged)."""
    if settings.cache_root:
        chosen = cache_folder(folder, settings.cache_root)
        try:
            os.makedirs(chosen, exist_ok=True)
            return chosen
        except OSError as error:
            from module.logger import log
            log.warning(f"下载缓存位置不可用，改用游戏文件夹：{type(error).__name__}")
    return cache_folder(folder)


def _get_for(get, settings: DownloadSettings, cancelled):
    if get is not None or not settings.limit:
        return get
    from .sophon.throttle import limited_get
    return limited_get(settings.limit, cancelled=cancelled)


def version_key(tag):
    """Sortable form of "0.75.0"; tags that aren't dotted numbers sort lowest."""
    return tuple(int(part) for part in tag.split(".")) if re.fullmatch(r"\d+(\.\d+)*", tag or "") else ()


@dataclass(frozen=True)
class Remote:
    """One build of the game as the server describes it."""
    server: servers.Server
    branch: api.Branch
    build: api.Build
    manifest: api.BuildManifest
    assets: tuple
    plugins: tuple

    @property
    def version(self):
        return self.build.tag


@dataclass(frozen=True)
class Status:
    folder: str
    server: servers.Server
    installed: str
    latest: str
    predownload: str = ""
    outdated_plugins: tuple = ()

    @property
    def update_available(self):
        if not self.latest:
            return False
        if self.installed != self.latest:
            return version_key(self.latest) > version_key(self.installed) or not version_key(self.installed)
        return bool(self.outdated_plugins)

    @property
    def predownload_available(self):
        return bool(self.predownload) and version_key(self.predownload) > version_key(self.installed)


def fetch_remote(server, branch, *, get=None, plugins=True) -> Remote:
    """The build on `branch` with its decoded manifest (and the current plugins). Raises SophonError."""
    build = api.get_build(server, branch, get=get)
    game = build.manifest("game") or build.manifests[0]
    try:
        assets = manifest.parse(api.download_manifest(game, get=get))
    except manifest.ManifestError as error:
        raise api.SophonError(f"manifest couldn't be read: {error}") from error
    return Remote(server, branch, build, game, assets, api.get_plugins(server, get=get) if plugins else ())


def check(config, *, get=None):
    """(Status, main Branch, pre-download Branch or None), without downloading the manifest.

    Raises SophonError. Returns (None, None, None) when no client is selected.
    """
    folder = game_folder(config)
    if folder is None:
        return None, None, None
    server = servers.resolve(config)
    main, pre = api.get_branches(server, get=get)
    if main is None:
        raise api.SophonError("getGameBranches: no main branch")
    latest = main.tag or api.get_build(server, main, get=get).tag
    plugins = api.get_plugins(server, get=get)
    state = local.read_state(folder)
    outdated = tuple(plugin.plugin_id for plugin in plugins if state.plugins.get(plugin.plugin_id) != plugin.version)
    status = Status(folder, server, state.version, latest, pre.tag if pre else "", outdated)
    return status, main, pre


def installed_records(folder, remote: Remote, *, get=None):
    """(old_md5, old_assets) for the installed build: its manifest when the server still has it,
    else the install's own pkg_version (which has no chunk layout, so nothing is reused from inside files).
    """
    state = local.read_state(folder)
    if state.version == remote.version:
        assets = remote.assets
    else:
        try:
            old = fetch_remote(remote.server, replace(remote.branch, tag=state.version), get=get, plugins=False)
            assets = old.assets if state.version and old.version == state.version else ()
        except api.SophonError:
            assets = ()
    if assets:
        return {asset.name: asset.md5 for asset in assets if not asset.is_directory}, assets
    return {path: md5 for path, (md5, _size) in state.pkg_version.items()}, ()


def expected(remote: Remote) -> dict:
    return local.expected_files(remote.assets, remote.plugins)


def ensure_idle():
    reason = repair.refuse_reason()
    if reason:
        raise Busy(reason)


def _lock_path(folder):
    from utils import paths
    return os.path.join(paths.cache_dir(), "game_files", f"{_folder_key(folder)}.lock")


@contextmanager
def files_lock(folder, path=None):
    """Only one update, repair or pre-download per game folder, across the window and scheduled runs.

    Raises Busy("files_busy") when another process (or job) holds it. The OS drops the lock if the
    holder dies, so a crash never leaves the folder locked.
    """
    path = path or _lock_path(folder)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    stream = open(path, "a+b")
    try:
        try:
            if os.name == "nt":
                import msvcrt
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise Busy("files_busy") from error
        try:
            yield
        finally:
            try:
                if os.name == "nt":
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
    finally:
        stream.close()


def run_verify(folder, remote: Remote, *, full=True, progress=None, cancelled=lambda: False):
    return verify.verify(folder, expected(remote), full=full, progress=progress, cancelled=cancelled)


def run_repair(folder, problems, remote: Remote, *, get=None, progress=None, cancelled=lambda: False,
               settings: DownloadSettings | None = None):
    """Raises Busy while the game or HNAUnlocker runs."""
    ensure_idle()
    settings = settings or DownloadSettings()
    # Its own part of the cache: clearing it after a repair mustn't throw away a pre-download.
    cache = os.path.join(_cache_for(folder, settings), "repair")
    with files_lock(folder):
        result = repair.repair(folder, problems, remote.assets, remote.manifest, remote.plugins,
                               cache=cache, get=_get_for(get, settings, cancelled), workers=settings.workers,
                               progress=progress, cancelled=cancelled)
    if result.ok:
        shutil.rmtree(cache, ignore_errors=True)
    return result


def run_update(folder, remote: Remote, *, get=None, progress=None, cancelled=lambda: False,
               settings: DownloadSettings | None = None):
    """Raises Busy while the game or HNAUnlocker runs."""
    ensure_idle()
    settings = settings or DownloadSettings()
    with files_lock(folder):
        old_md5, old_assets = installed_records(folder, remote, get=get)
        return update.update(folder, remote.assets, remote.manifest, remote.plugins, version=remote.version,
                             old_md5=old_md5, old_assets=old_assets, cache=_cache_for(folder, settings),
                             get=_get_for(get, settings, cancelled), workers=settings.workers,
                             progress=progress, cancelled=cancelled, refuse=repair.refuse_reason)


def run_predownload(folder, server, pre: api.Branch, installed: Remote, *, get=None, progress=None,
                    cancelled=lambda: False, settings: DownloadSettings | None = None):
    """Download the pre-download build's new chunks into the cache; `installed` is the current build."""
    settings = settings or DownloadSettings()
    target = fetch_remote(server, pre, get=get, plugins=False)
    old_md5 = {asset.name: asset.md5 for asset in installed.assets if not asset.is_directory}
    with files_lock(folder):
        return update.predownload(folder, target.assets, target.manifest, old_md5=old_md5,
                                  old_assets=installed.assets, cache=_cache_for(folder, settings),
                                  get=_get_for(get, settings, cancelled), workers=settings.workers,
                                  progress=progress, cancelled=cancelled)


# ── Fresh install (PLAN.md, M4 step 8) ─────────────────────────────────────────────────────────────

INSTALL_MARKER = ".nanafey-installing"
# What HoYoPlay writes into a fresh install's config.ini besides the versions (seen on a real CN install).
INSTALL_CONFIG = "[General]\r\nchannel=1\r\nsub_channel=1\r\ncps=mihoyo\r\n"


def default_install_folder():
    drive = os.environ.get("SystemDrive", "C:")
    return os.path.join(drive + os.sep, "Games", "Nexus Anima")


def install_state(folder) -> str:
    """What's in a folder chosen for an install:
    "new" (missing or empty), "resume" (an install Nanafey started there), "installed" (a game is
    already there: use it instead), "not_empty" (other files: refuse), "invalid" (not a usable path).
    """
    if not folder or not os.path.isabs(folder):
        return "invalid"
    if os.path.isfile(folder):
        return "invalid"
    if not os.path.isdir(folder):
        return "new"
    try:
        names = os.listdir(folder)
    except OSError:
        return "invalid"
    if INSTALL_MARKER in names:
        return "resume"
    if GAME_EXE in names:
        return "installed"
    return "new" if not names else "not_empty"


@dataclass
class InstallResult:
    version: str = ""
    total: int = 0              # Bytes the finished install takes
    repaired: tuple = ()
    failed: dict = None
    cancelled: bool = False
    error: str = ""             # "no_space", "not_empty", "invalid"

    @property
    def ok(self):
        return not self.failed and not self.error and not self.cancelled


def latest_remote(config, *, get=None) -> Remote:
    """The current build of the chosen server's main branch, to install. Raises SophonError."""
    server = servers.resolve(config)
    main, _pre = api.get_branches(server, get=get)
    if main is None:
        raise api.SophonError("getGameBranches: no main branch")
    return fetch_remote(server, main, get=get)


def run_install(folder, remote: Remote, *, get=None, progress=None, cancelled=lambda: False,
                settings: DownloadSettings | None = None, free_space=shutil.disk_usage) -> InstallResult:
    """Download the whole game into `folder` (new, empty, or an install Nanafey started there).

    Files are built one at a time from their chunks and only moved into place once their MD5 matches,
    so stopping leaves finished files that the next try keeps. config.ini (versions, as HoYoPlay
    writes it) comes last, then the marker is removed: until then the folder is "resume".
    """
    settings = settings or DownloadSettings()
    state = install_state(folder)
    result = InstallResult(version=remote.version, failed={})
    if state in ("invalid", "not_empty", "installed"):
        result.error = "not_empty" if state != "invalid" else "invalid"
        return result
    os.makedirs(folder, exist_ok=True)
    with files_lock(folder):
        marker = os.path.join(folder, INSTALL_MARKER)
        with open(marker, "w", encoding="utf-8") as stream:
            stream.write(remote.version)
        wanted = expected(remote)
        result.total = sum(item.size for item in wanted.values())
        problems = verify.verify(folder, wanted, full=False, cancelled=cancelled).problems
        try:
            if free_space(folder).free < sum(p.expected.size for p in problems) + update.SPACE_MARGIN:
                result.error = "no_space"
                return result
        except OSError:
            pass
        cache = os.path.join(_cache_for(folder, settings), "install")
        fixed = repair.repair(folder, problems, remote.assets, remote.manifest, remote.plugins, cache=cache,
                              get=_get_for(get, settings, cancelled), workers=settings.workers, progress=progress,
                              cancelled=cancelled, free_space=free_space, keep_chunks=False)
        result.repaired, result.failed, result.cancelled = tuple(fixed.repaired), dict(fixed.failed), fixed.cancelled
        if not result.ok:
            return result
        config = os.path.join(folder, "config.ini")
        versions = {plugin.plugin_id: plugin.version for plugin in remote.plugins}
        with open(config + ".tmp", "w", encoding="utf-8", newline="") as stream:
            stream.write(update.updated_config(INSTALL_CONFIG, remote.version, versions))
        os.replace(config + ".tmp", config)
        shutil.rmtree(cache, ignore_errors=True)
        os.remove(marker)
    return result
