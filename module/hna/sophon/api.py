"""HoYoPlay's download API for Nexus Anima: branches, Sophon builds, game plugins, manifests.

Read-only HTTP; nothing here touches the game folder. Every call takes an injectable `get` so tests run
offline, retries a bounded number of times, and raises SophonError with a message for the log.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from ..servers import Server

TIMEOUT = 20
ATTEMPTS = 3
MAX_MANIFEST_BYTES = 64 * 1024 * 1024


class SophonError(RuntimeError):
    """The download API or a manifest couldn't be used."""


@dataclass(frozen=True)
class Branch:
    package_id: str
    password: str
    branch: str
    tag: str


@dataclass(frozen=True)
class BuildManifest:
    category: str
    matching_field: str
    manifest_id: str
    manifest_md5: str        # MD5 of the decompressed manifest
    manifest_prefix: str
    manifest_compressed: bool
    chunk_prefix: str
    chunk_compressed: bool
    file_count: int
    chunk_count: int
    size: int                # Installed bytes
    download_size: int

    @property
    def manifest_url(self):
        return f"{self.manifest_prefix.rstrip('/')}/{self.manifest_id}"

    def chunk_url(self, name):
        return f"{self.chunk_prefix.rstrip('/')}/{name}"


@dataclass(frozen=True)
class Build:
    tag: str
    build_id: str
    manifests: tuple[BuildManifest, ...]

    def manifest(self, matching_field="game"):
        return next((m for m in self.manifests if m.matching_field == matching_field), None)


@dataclass(frozen=True)
class PluginFile:
    path: str
    md5: str
    size: int


@dataclass(frozen=True)
class Plugin:
    plugin_id: str
    version: str
    url: str
    md5: str
    size: int
    files: tuple[PluginFile, ...] = field(default=())


def _https(value):
    if not isinstance(value, str):
        return ""
    parts = urlsplit(value.strip())
    return value.strip() if parts.scheme == "https" and parts.netloc else ""


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _request(get, url, params=None, *, binary=False, sleep=time.sleep):
    last = None
    for attempt in range(ATTEMPTS):
        try:
            response = get(url, params=params, timeout=TIMEOUT)
            if getattr(response, "status_code", 200) != 200:
                raise SophonError(f"HTTP {response.status_code}")
            return response.content if binary else response.json()
        except Exception as error:  # Network, HTTP or JSON problems all retry the same way.
            last = error
            if attempt + 1 < ATTEMPTS:
                sleep(1 + attempt)
    raise SophonError(f"{urlsplit(url).path}: {last}") from last


def _data(payload, endpoint):
    if not isinstance(payload, dict) or payload.get("retcode") != 0 or not isinstance(payload.get("data"), dict):
        code = payload.get("retcode") if isinstance(payload, dict) else None
        raise SophonError(f"{endpoint}: retcode {code}")
    return payload["data"]


def zstd_decompress(data: bytes) -> bytes:
    """Sophon compresses manifests and chunks with zstd. Python 3.14 has it built in (compression.zstd);
    on 3.12 / 3.13 the same module comes from backports.zstd, which py7zr already installs."""
    try:
        from compression import zstd
    except ImportError:
        from backports import zstd
    return zstd.decompress(data)


def _default_get(get):
    if get is not None:
        return get
    import requests
    return requests.get


def get_branches(server: Server, *, get=None) -> tuple[Branch | None, Branch | None]:
    """(main, pre_download) branches for the server's game; either can be None."""
    get = _default_get(get)
    data = _data(_request(get, f"{server.hyp_api}/getGameBranches",
                          {"launcher_id": server.launcher_id, "game_ids[]": server.game_id}), "getGameBranches")

    def branch(node):
        if not isinstance(node, dict) or not node.get("package_id") or not node.get("password"):
            return None
        return Branch(str(node["package_id"]), str(node["password"]), str(node.get("branch") or "main"),
                      str(node.get("tag") or ""))

    for item in data.get("game_branches") or ():
        if isinstance(item, dict) and (item.get("game") or {}).get("id") == server.game_id:
            return branch(item.get("main")), branch(item.get("pre_download"))
    return None, None


def get_build(server: Server, branch: Branch, *, get=None) -> Build:
    get = _default_get(get)
    params = {"branch": branch.branch, "package_id": branch.package_id, "password": branch.password}
    if branch.tag:
        params["tag"] = branch.tag
    data = _data(_request(get, f"{server.sophon_api}/getBuild", params), "getBuild")
    manifests = []
    for item in data.get("manifests") or ():
        if not isinstance(item, dict):
            continue
        manifest, download = item.get("manifest") or {}, item.get("manifest_download") or {}
        chunks, stats = item.get("chunk_download") or {}, item.get("stats") or {}
        prefix, chunk_prefix = _https(download.get("url_prefix")), _https(chunks.get("url_prefix"))
        if not (manifest.get("id") and prefix and chunk_prefix):
            continue
        manifests.append(BuildManifest(
            str(item.get("category_name") or ""), str(item.get("matching_field") or ""), str(manifest["id"]),
            str(manifest.get("checksum") or "").lower(), prefix, _int(download.get("compression")) == 1,
            chunk_prefix, _int(chunks.get("compression")) == 1, _int(stats.get("file_count")),
            _int(stats.get("chunk_count")), _int(stats.get("uncompressed_size")), _int(stats.get("compressed_size"))))
    if not manifests:
        raise SophonError("getBuild: no usable manifest")
    return Build(str(data.get("tag") or branch.tag), str(data.get("build_id") or ""), tuple(manifests))


def get_plugins(server: Server, *, get=None) -> tuple[Plugin, ...]:
    """Game plugins HoYoPlay lays over the base build (files patched after install)."""
    get = _default_get(get)
    data = _data(_request(get, f"{server.hyp_api}/getGamePlugins",
                          {"launcher_id": server.launcher_id, "game_ids[]": server.game_id}), "getGamePlugins")
    plugins = []
    for release in data.get("plugin_releases") or ():
        if not isinstance(release, dict) or (release.get("game") or {}).get("id") != server.game_id:
            continue
        for item in release.get("plugins") or ():
            package = item.get("plugin_pkg") if isinstance(item, dict) else None
            if not isinstance(package, dict) or not _https(package.get("url")):
                continue
            try:
                entries = json.loads(package.get("validation") or "[]")
            except ValueError:
                entries = []
            files = tuple(PluginFile(str(e["path"]).replace("\\", "/"), str(e.get("md5") or "").lower(),
                                     _int(e.get("size")))
                          for e in entries if isinstance(e, dict) and e.get("path"))
            plugins.append(Plugin(str(item.get("plugin_id") or ""), str(item.get("version") or ""),
                                  _https(package["url"]), str(package.get("md5") or "").lower(),
                                  _int(package.get("size")), files))
    return tuple(plugins)


def download_manifest(manifest: BuildManifest, *, get=None) -> bytes:
    """The decompressed manifest, checked against its MD5. Raises SophonError."""
    get = _default_get(get)
    raw = _request(get, manifest.manifest_url, binary=True)
    if len(raw) > MAX_MANIFEST_BYTES:
        raise SophonError("manifest too large")
    if manifest.manifest_compressed:
        try:
            data = zstd_decompress(raw)
        except Exception as error:
            raise SophonError(f"manifest couldn't be decompressed: {error}") from error
    else:
        data = raw
    if manifest.manifest_md5 and hashlib.md5(data).hexdigest() != manifest.manifest_md5:
        raise SophonError("manifest checksum mismatch")
    return data
