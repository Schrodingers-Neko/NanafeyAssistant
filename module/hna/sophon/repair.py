"""Repair the files verify found missing or different (PLAN.md, M4 step 3).

Base-build files are rebuilt from their Sophon chunks; files a plugin covers are taken from the plugin
package. Every downloaded chunk, package and finished file is checked against its MD5 before anything
in the game folder changes, and each file replaces the old one in a single rename from a staging folder
inside the game folder (same volume). A cancel or failure leaves the files not yet replaced as they were.
The caller must make sure the game and HNAUnlocker aren't running (see `refuse_reason`).
"""
from __future__ import annotations

import hashlib
import os
import shutil
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .api import TIMEOUT, BuildManifest, Plugin, SophonError, zstd_decompress
from .manifest import Asset
from .verify import Problem, safe_path

STAGING = ".nanafey-staging"
ATTEMPTS = 3
SPACE_MARGIN = 256 * 1024 * 1024


class RepairCancelled(Exception):
    pass


@dataclass
class RepairResult:
    repaired: list = field(default_factory=list)   # paths
    failed: dict = field(default_factory=dict)      # path -> reason
    cancelled: bool = False

    @property
    def ok(self):
        return not self.failed and not self.cancelled


def refuse_reason(game_process="NexusAnima.exe"):
    """Why repair can't start now, or "" (the game or HNAUnlocker would hold the files open)."""
    try:
        import psutil
        names = {(p.info["name"] or "").lower() for p in psutil.process_iter(attrs=["name"])}
    except Exception:
        return ""
    if game_process.lower() in names:
        return "game_running"
    if "hnaunlocker.exe" in names:
        return "unlocker_running"
    return ""


def md5_file(path):
    digest = hashlib.md5()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _default_get(get):
    if get is not None:
        return get
    import requests
    return requests.get


class _Progress:
    def __init__(self, total, callback):
        self.total, self.callback, self.done = total, callback, 0
        self.lock = threading.Lock()

    def add(self, count):
        with self.lock:
            self.done += count
            done = self.done
        if self.callback is not None:
            self.callback(done, self.total)


def _fetch(get, url, check, cancelled):
    """Download url and return its bytes once check(bytes) passes. Raises SophonError."""
    last = None
    for _ in range(ATTEMPTS):
        if cancelled():
            raise RepairCancelled()
        try:
            response = get(url, timeout=TIMEOUT)
            if getattr(response, "status_code", 200) != 200:
                raise SophonError(f"HTTP {response.status_code}")
            data = response.content
            check(data)
            return data
        except RepairCancelled:
            raise
        except Exception as error:  # Network, HTTP or checksum: retry, then give up on this item.
            last = error
    raise SophonError(str(last))


def _decompressed(chunk, manifest: BuildManifest, raw):
    """The chunk's bytes once they decompress and match its MD5. Raises SophonError."""
    try:
        data = zstd_decompress(raw) if manifest.chunk_compressed else raw
    except Exception as error:
        raise SophonError(f"chunk {chunk.name} is damaged") from error
    if hashlib.md5(data).hexdigest() != chunk.md5:
        raise SophonError(f"chunk {chunk.name} checksum mismatch")
    return data


def cached_chunk(chunk, manifest: BuildManifest, cache):
    """The decompressed chunk from the cache, or None when it isn't there or isn't valid."""
    try:
        with open(os.path.join(cache, chunk.name), "rb") as stream:
            return _decompressed(chunk, manifest, stream.read())
    except Exception:  # Not cached, unreadable, or damaged: the caller downloads it again.
        return None


def download_chunk(chunk, manifest: BuildManifest, cache, get, cancelled, keep=True):
    """Download the chunk, keep it in the cache (unless keep is False), and return it decompressed.
    Raises SophonError."""
    checked = {}

    def check(raw):
        checked["data"] = _decompressed(chunk, manifest, raw)

    raw = _fetch(get, manifest.chunk_url(chunk.name), check, cancelled)
    if not keep:
        return checked["data"]
    cached = os.path.join(cache, chunk.name)
    try:
        with open(cached + ".part", "wb") as stream:
            stream.write(raw)
        os.replace(cached + ".part", cached)
    except OSError:
        pass  # The cache only saves a later download; a write failure isn't fatal.
    return checked["data"]


def _chunk_bytes(chunk, manifest: BuildManifest, cache, get, cancelled, progress, keep=True):
    """The decompressed chunk, from the cache when it's there and still valid."""
    data = cached_chunk(chunk, manifest, cache)
    if data is None:
        data = download_chunk(chunk, manifest, cache, get, cancelled, keep)
    progress.add(chunk.size)
    return data


def _build_from_chunks(asset: Asset, target, manifest, cache, get, cancelled, progress, workers, keep=True):
    with open(target, "wb") as stream:
        stream.truncate(asset.size)
    lock = threading.Lock()

    def write(chunk):
        data = _chunk_bytes(chunk, manifest, cache, get, cancelled, progress, keep)
        with lock, open(target, "r+b") as stream:
            stream.seek(chunk.offset)
            stream.write(data)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for _ in pool.map(write, asset.chunks):
            pass
    if md5_file(target) != asset.md5:
        raise SophonError("assembled file checksum mismatch")


def plugin_package(plugin: Plugin, cache, get, cancelled):
    path = os.path.join(cache, f"plugin-{plugin.plugin_id}-{plugin.version}.zip")
    if os.path.isfile(path) and (not plugin.md5 or md5_file(path) == plugin.md5):
        return path

    def check(data):
        if plugin.md5 and hashlib.md5(data).hexdigest() != plugin.md5:
            raise SophonError("plugin package checksum mismatch")

    data = _fetch(get, plugin.url, check, cancelled)
    with open(path + ".part", "wb") as stream:
        stream.write(data)
    os.replace(path + ".part", path)
    return path


def extract_plugin_file(package, member, expected, target):
    with zipfile.ZipFile(package) as archive, archive.open(member) as source, open(target, "wb") as stream:
        shutil.copyfileobj(source, stream, 4 * 1024 * 1024)
    if expected.md5 and md5_file(target) != expected.md5:
        raise SophonError("extracted file checksum mismatch")


def repair(folder, problems: list[Problem], assets: tuple[Asset, ...], manifest: BuildManifest,
           plugins: tuple[Plugin, ...] = (), *, cache, get=None, workers=8, progress=None,
           cancelled=lambda: False, free_space=shutil.disk_usage, keep_chunks=True) -> RepairResult:
    """Fix every problem. Never raises for one file: its reason goes to result.failed.

    keep_chunks=False doesn't cache the chunks it downloads: a fresh install would otherwise need the
    game's size twice over (the finished files are what a resumed install skips)."""
    get = _default_get(get)
    result = RepairResult()
    by_name = {asset.name: asset for asset in assets}
    by_plugin = {f"plugin:{plugin.plugin_id}": plugin for plugin in plugins}
    staging = os.path.join(folder, STAGING)
    os.makedirs(cache, exist_ok=True)

    needed = sum(problem.expected.size for problem in problems)
    try:
        if free_space(folder).free < needed + SPACE_MARGIN:
            for problem in problems:
                result.failed[problem.path] = "no_space"
            return result
    except OSError:
        pass
    download = sum(chunk.size for p in problems if p.expected.source == "base" and p.path in by_name
                   for chunk in by_name[p.path].chunks)
    tracker = _Progress(download, progress)

    try:
        os.makedirs(staging, exist_ok=True)
        for index, problem in enumerate(problems):
            if cancelled():
                raise RepairCancelled()
            final = safe_path(folder, problem.path)
            if final is None:
                result.failed[problem.path] = "unsafe_path"
                continue
            staged = os.path.join(staging, f"{index}.tmp")
            try:
                if problem.expected.source == "base":
                    asset = by_name.get(problem.path)
                    if asset is None:
                        result.failed[problem.path] = "not_in_manifest"
                        continue
                    _build_from_chunks(asset, staged, manifest, cache, get, cancelled, tracker, workers,
                                       keep_chunks)
                else:
                    plugin = by_plugin.get(problem.expected.source)
                    if plugin is None:
                        result.failed[problem.path] = "plugin_unavailable"
                        continue
                    package = plugin_package(plugin, cache, get, cancelled)
                    extract_plugin_file(package, problem.path, problem.expected, staged)
                os.makedirs(os.path.dirname(final), exist_ok=True)
                os.replace(staged, final)  # The only change to the game folder, one file at a time.
                result.repaired.append(problem.path)
            except RepairCancelled:
                raise
            except (SophonError, OSError, KeyError, zipfile.BadZipFile) as error:
                result.failed[problem.path] = str(error) or type(error).__name__
            finally:
                try:
                    os.remove(staged)
                except OSError:
                    pass
    except RepairCancelled:
        result.cancelled = True
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return result
