"""Update an installed client to a newer build (PLAN.md, M4 step 4), and pre-download one (step 5).

The target is the new base build with the current plugins on top. Files that are already right stay;
every other file is produced in a staging folder inside the game folder: base files from their chunks
(taken from the same chunk inside a local file when it is there, then the chunk cache, then the CDN),
plugin files from the plugin package. Everything is checked against its MD5 before the game folder
changes. Then the files are swapped in by rename. Each file they replace is kept aside until the end,
so a swap that fails part-way is rolled back and the old version stays playable. `config.ini`
(game_version and plugin versions) is swapped in with the files; `pkg_version` is a file of the build.

A cancel or failure before the swap leaves the game folder as it was. Downloaded chunks stay in the
cache, so starting again later doesn't download them twice. Pre-download fills the same cache.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .api import BuildManifest, Plugin, SophonError
from .local import Expected, expected_files
from .manifest import Asset
from .repair import (SPACE_MARGIN, RepairCancelled, cached_chunk, download_chunk, extract_plugin_file,
                     md5_file, plugin_package)
from .verify import safe_path

STAGING = ".nanafey-update"
CONFIG = "config.ini"


@dataclass
class Plan:
    keep: list = field(default_factory=list)       # paths already right
    build: list = field(default_factory=list)      # Expected for each file to produce
    remove: list = field(default_factory=list)     # paths of the old build that the new one doesn't have
    stage_bytes: int = 0                           # bytes of the files to produce
    download_bytes: int = 0                        # compressed bytes not in the cache (local reuse can save more)


@dataclass
class UpdateResult:
    version: str = ""
    updated: list = field(default_factory=list)
    removed: list = field(default_factory=list)
    failed: dict = field(default_factory=dict)     # path -> reason
    error: str = ""         # "no_space", "unsafe_path", "swap_failed", "rollback_failed", or refuse()'s reason
    cancelled: bool = False

    @property
    def ok(self):
        return not self.failed and not self.error and not self.cancelled


def _never():
    return False


class _Counter:
    def __init__(self, stage, total, callback):
        self.stage, self.total, self.callback = stage, total, callback
        self.done = self.downloaded = 0
        self.lock = threading.Lock()

    def add(self, done=0, downloaded=0):
        with self.lock:
            self.done += done
            self.downloaded += downloaded
            snapshot = (self.stage, self.done, self.total, self.downloaded)
        if self.callback is not None:
            self.callback(*snapshot)


def plan_update(folder, assets: tuple[Asset, ...], plugins: tuple[Plugin, ...] = (), *, old_md5=None,
                cache=None, progress=None, cancelled=_never) -> Plan:
    """What an update to `assets` + `plugins` has to do.

    old_md5 is {path: md5} of the installed base build (its manifest, or its pkg_version). A file whose
    size matches and whose recorded MD5 is the new one is kept without reading it; plugin files and files
    without a matching record are hashed. Raises RepairCancelled.
    """
    old_md5 = old_md5 or {}
    expected = expected_files(assets, plugins)
    plugin_paths = {path for path, item in expected.items() if item.source != "base"}
    plan = Plan()
    to_hash = []
    for path, item in sorted(expected.items()):
        final = safe_path(folder, path)
        try:
            size = os.path.getsize(final) if final else None
        except OSError:
            size = None
        if size != item.size or not item.md5:
            plan.build.append(item)
        elif path not in plugin_paths and old_md5.get(path) == item.md5:
            plan.keep.append(path)
        else:
            to_hash.append((item, final))
    counter = _Counter("check", sum(item.size for item, _ in to_hash), progress)
    for item, final in to_hash:
        if cancelled():
            raise RepairCancelled()
        try:
            same = md5_file(final) == item.md5
        except OSError:
            same = False
        if same:
            plan.keep.append(item.path)
        else:
            plan.build.append(item)
        counter.add(item.size)
    plan.build.sort(key=lambda item: item.path)
    plan.keep.sort()
    plan.remove = sorted(path for path in old_md5 if path not in expected
                         and (final := safe_path(folder, path)) and os.path.isfile(final))
    plan.stage_bytes = sum(item.size for item in plan.build)

    by_name = {asset.name: asset for asset in assets}
    seen = set()
    for item in plan.build:
        if item.source == "base" and item.path in by_name:
            for chunk in by_name[item.path].chunks:
                if chunk.name not in seen:
                    seen.add(chunk.name)
                    if not (cache and os.path.isfile(os.path.join(cache, chunk.name))):
                        plan.download_bytes += chunk.size
    by_plugin = {f"plugin:{plugin.plugin_id}": plugin for plugin in plugins}
    for source in {item.source for item in plan.build if item.source != "base"}:
        plugin = by_plugin.get(source)
        if plugin is not None and not (cache and os.path.isfile(
                os.path.join(cache, f"plugin-{plugin.plugin_id}-{plugin.version}.zip"))):
            plan.download_bytes += plugin.size
    return plan


def local_chunks(folder, *asset_lists) -> dict:
    """{chunk md5: [(file, offset, size)]} for chunks that should already be inside local files.

    Pass the installed build's assets (when its manifest is known) and the new assets that are kept.
    A chunk read from a local file is still checked against its MD5 before it is used.
    """
    index = {}
    for assets in asset_lists:
        for asset in assets or ():
            path = safe_path(folder, asset.name)
            if path is None or not os.path.isfile(path):
                continue
            for chunk in asset.chunks:
                if chunk.md5 and chunk.size_decompressed:
                    index.setdefault(chunk.md5, []).append((path, chunk.offset, chunk.size_decompressed))
    return index


def _local_chunk(chunk, index):
    for path, offset, size in index.get(chunk.md5, ()):
        try:
            with open(path, "rb") as stream:
                stream.seek(offset)
                data = stream.read(size)
        except OSError:
            continue
        if hashlib.md5(data).hexdigest() == chunk.md5:
            return data
    return None


def updated_config(text: str, version: str, plugin_versions: dict) -> str:
    """config.ini with [General] game_version and plugin_<id>_version set; every other line kept."""
    newline = "\r\n" if "\r\n" in text or not text else "\n"
    lines = text.splitlines()
    wanted = {"game_version": version}
    wanted.update({f"plugin_{plugin_id}_version": value for plugin_id, value in plugin_versions.items()})
    start = next((i for i, line in enumerate(lines) if line.strip().lower() == "[general]"), None)
    if start is None:
        lines = ["[General]"] + lines
        start = 0
    end = next((i for i in range(start + 1, len(lines)) if lines[i].strip().startswith("[")), len(lines))
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1  # New keys go after the section's last line, not after a blank separator.
    for i in range(start + 1, end):
        key = lines[i].partition("=")[0].strip()
        if key in wanted:
            lines[i] = f"{key}={wanted.pop(key)}"
    lines[end:end] = [f"{key}={value}" for key, value in wanted.items()]
    return newline.join(lines) + newline


def _read_config(folder):
    try:
        with open(os.path.join(folder, CONFIG), "rb") as stream:
            raw = stream.read()
    except OSError:
        return "", False
    bom = raw.startswith(b"\xef\xbb\xbf")
    return raw.decode("utf-8-sig", errors="replace"), bom


def _stage_files(folder, plan, by_name, by_plugin, sources, manifest, staging, cache, get, workers, counter,
                 cancelled):
    """Produce every file of the plan in staging. Returns {path: staged file}; raises on the first failure."""
    staged = {item.path: os.path.join(staging, "new", f"{index}.tmp") for index, item in enumerate(plan.build)}
    os.makedirs(os.path.join(staging, "new"), exist_ok=True)
    index = local_chunks(folder, *sources)
    jobs, locks, failure = [], {}, {}
    for item in plan.build:
        if item.source != "base":
            continue
        asset = by_name.get(item.path)
        if asset is None:
            raise _Failed(item.path, "not_in_manifest")
        with open(staged[item.path], "wb") as stream:
            stream.truncate(asset.size)
        locks[item.path] = threading.Lock()
        jobs.extend((item.path, chunk) for chunk in asset.chunks)

    def write(job):
        path, chunk = job
        if failure or cancelled():
            return
        try:
            data = _local_chunk(chunk, index)
            downloaded = 0
            if data is None:
                data = cached_chunk(chunk, manifest, cache)
            if data is None:
                data = download_chunk(chunk, manifest, cache, get, cancelled)
                downloaded = chunk.size
            with locks[path], open(staged[path], "r+b") as stream:
                stream.seek(chunk.offset)
                stream.write(data)
            counter.add(len(data), downloaded)
        except RepairCancelled:
            pass
        except (SophonError, OSError) as error:
            failure.setdefault("error", (path, str(error) or type(error).__name__))

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for _ in pool.map(write, jobs):
            pass
    if cancelled():
        raise RepairCancelled()
    if failure:
        raise _Failed(*failure["error"])
    for item in plan.build:
        if item.source == "base" and md5_file(staged[item.path]) != item.md5:
            raise _Failed(item.path, "assembled file checksum mismatch")

    for item in plan.build:
        if item.source == "base":
            continue
        if cancelled():
            raise RepairCancelled()
        plugin = by_plugin.get(item.source)
        if plugin is None:
            raise _Failed(item.path, "plugin_unavailable")
        try:
            package = plugin_package(plugin, cache, get, cancelled)
            extract_plugin_file(package, item.path, item, staged[item.path])
        except RepairCancelled:
            raise
        except Exception as error:
            raise _Failed(item.path, str(error) or type(error).__name__) from error
        counter.add(item.size)
    return staged


class _Failed(Exception):
    def __init__(self, path, reason):
        super().__init__(reason)
        self.path, self.reason = path, reason


def _swap(folder, staging, pairs, remove):
    """Move each staged file into place and each removed file aside; undo everything on an error.

    Returns "" or "swap_failed" / "rollback_failed" (the second means some files couldn't be put back).
    """
    aside = os.path.join(staging, "old")
    os.makedirs(aside, exist_ok=True)
    done = []  # (final, kept copy or None, new file placed)
    try:
        for number, (source, final) in enumerate(pairs):
            os.makedirs(os.path.dirname(final), exist_ok=True)
            kept = None
            if os.path.lexists(final):
                kept = os.path.join(aside, f"{number}.old")
                os.replace(final, kept)
            done.append([final, kept, False])
            os.replace(source, final)
            done[-1][2] = True
        for number, final in enumerate(remove, len(pairs)):
            kept = os.path.join(aside, f"{number}.old")
            os.replace(final, kept)
            done.append([final, kept, False])
        return ""
    except OSError:
        broken = False
        for final, kept, placed in reversed(done):
            try:
                if placed:
                    os.remove(final)
                if kept is not None:
                    os.replace(kept, final)
            except OSError:
                broken = True
        return "rollback_failed" if broken else "swap_failed"


def _same_disk(a, b):
    try:
        return os.stat(a).st_dev == os.stat(b).st_dev
    except OSError:
        return os.path.splitdrive(os.path.abspath(a))[0].lower() == os.path.splitdrive(os.path.abspath(b))[0].lower()


def _room(folder, cache, stage_bytes, download_bytes, free_space):
    """Enough free space for the staged files (next to the game) and the downloads (in the cache)?
    The cache can live on another disk (Settings → 下载缓存位置)."""
    if _same_disk(folder, cache):
        return free_space(folder).free >= stage_bytes + download_bytes + SPACE_MARGIN
    return (free_space(folder).free >= stage_bytes + SPACE_MARGIN
            and free_space(cache).free >= download_bytes + SPACE_MARGIN)


def update(folder, assets: tuple[Asset, ...], manifest: BuildManifest, plugins: tuple[Plugin, ...] = (), *,
           version, old_md5=None, old_assets=(), cache, get=None, workers=8, progress=None,
           cancelled=_never, free_space=shutil.disk_usage, clear_cache=True, refuse=lambda: "") -> UpdateResult:
    """Bring the game folder to `version`. Never raises for a file or the network: see the result.

    progress(stage, done, total, downloaded) with stage "check" (hashing files), "download"
    (producing files; done/total are their bytes, downloaded the compressed bytes fetched so far) and
    "apply" (swapping in, not cancellable). refuse() is asked again right before the swap: a reason
    (say the game was started meanwhile) stops there, with the folder unchanged and the downloads kept.
    """
    if get is None:
        import requests
        get = requests.get
    result = UpdateResult(version=version)
    staging = os.path.join(folder, STAGING)
    os.makedirs(cache, exist_ok=True)
    try:
        plan = plan_update(folder, assets, plugins, old_md5=old_md5, cache=cache, progress=progress,
                           cancelled=cancelled)
        try:
            if not _room(folder, cache, plan.stage_bytes, plan.download_bytes, free_space):
                result.error = "no_space"
                return result
        except OSError:
            pass
        if any(safe_path(folder, item.path) is None for item in plan.build):
            result.error = "unsafe_path"
            return result

        by_name = {asset.name: asset for asset in assets}
        sources = (tuple(old_assets or ()), tuple(by_name[path] for path in plan.keep if path in by_name))
        by_plugin = {f"plugin:{plugin.plugin_id}": plugin for plugin in plugins}
        counter = _Counter("download", plan.stage_bytes, progress)
        shutil.rmtree(staging, ignore_errors=True)
        try:
            staged = _stage_files(folder, plan, by_name, by_plugin, sources, manifest, staging, cache, get,
                                  workers, counter, cancelled)
        except _Failed as failure:
            result.failed[failure.path] = failure.reason
            return result

        text, bom = _read_config(folder)
        config = updated_config(text, version, {plugin.plugin_id: plugin.version for plugin in plugins})
        staged_config = os.path.join(staging, "new", CONFIG)
        with open(staged_config, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as stream:
            stream.write(config)
        if cancelled():
            raise RepairCancelled()
        reason = refuse()
        if reason:
            result.error = reason
            return result

        if progress is not None:
            progress("apply", 0, 1, counter.downloaded)
        pairs = [(staged[item.path], safe_path(folder, item.path)) for item in plan.build]
        pairs.append((staged_config, os.path.join(folder, CONFIG)))
        removed = [safe_path(folder, path) for path in plan.remove]
        result.error = _swap(folder, staging, pairs, removed)
        if not result.error:
            result.updated = [item.path for item in plan.build]
            result.removed = list(plan.remove)
            if progress is not None:
                progress("apply", 1, 1, counter.downloaded)
    except RepairCancelled:
        result.cancelled = True
    except OSError as error:  # Writing to staging, e.g. the disk filled up anyway: the folder is unchanged.
        result.failed[STAGING] = str(error) or type(error).__name__
    finally:
        if result.error != "rollback_failed":
            shutil.rmtree(staging, ignore_errors=True)  # Kept after a broken rollback: it holds the old files.
    if result.ok and clear_cache:
        shutil.rmtree(cache, ignore_errors=True)
    return result


@dataclass
class PredownloadResult:
    downloaded: int = 0                            # chunks fetched now
    already: int = 0                               # chunks already in the cache
    total_bytes: int = 0
    failed: dict = field(default_factory=dict)     # chunk name -> reason
    error: str = ""                                # "no_space"
    cancelled: bool = False

    @property
    def ok(self):
        return not self.failed and not self.error and not self.cancelled


def predownload(folder, assets: tuple[Asset, ...], manifest: BuildManifest, *, old_md5=None, old_assets=(),
                cache, get=None, workers=8, progress=None, cancelled=_never,
                free_space=shutil.disk_usage) -> PredownloadResult:
    """Download into the cache the chunks a later update to `assets` will need. Reads the game folder only.

    Files whose recorded MD5 already matches are skipped, and so are chunks the installed build's
    manifest (old_assets) has, since update takes those from the local files. progress(stage, done,
    total, downloaded) with stage "download" in compressed bytes.
    """
    if get is None:
        import requests
        get = requests.get
    old_md5 = old_md5 or {}
    result = PredownloadResult()
    local = {chunk.md5 for asset in old_assets or () for chunk in asset.chunks}
    needed, seen = [], set()
    for asset in assets:
        if asset.is_directory or old_md5.get(asset.name) == asset.md5:
            continue
        for chunk in asset.chunks:
            if chunk.name in seen or chunk.md5 in local:
                continue
            seen.add(chunk.name)
            if os.path.isfile(os.path.join(cache, chunk.name)):
                result.already += 1
            else:
                needed.append(chunk)
    result.total_bytes = sum(chunk.size for chunk in needed)
    os.makedirs(cache, exist_ok=True)
    try:
        if free_space(cache).free < result.total_bytes + SPACE_MARGIN:
            result.error = "no_space"
            return result
    except OSError:
        pass
    counter = _Counter("download", result.total_bytes, progress)
    lock = threading.Lock()

    def fetch(chunk):
        if cancelled():
            return
        try:
            download_chunk(chunk, manifest, cache, get, cancelled)
        except RepairCancelled:
            return
        except SophonError as error:
            with lock:
                result.failed[chunk.name] = str(error)
            return
        with lock:
            result.downloaded += 1
        counter.add(chunk.size, chunk.size)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for _ in pool.map(fetch, needed):
            pass
    result.cancelled = cancelled()
    return result
