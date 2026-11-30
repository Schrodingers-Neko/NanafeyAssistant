import hashlib
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from module.hna import servers
from module.hna.sophon import api, local, manifest, verify


# ── A tiny protobuf writer, to build manifests the decoder must read ──────────────────────────────

def varint(value):
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)


def field(number, value):
    if isinstance(value, int):
        return varint(number << 3) + varint(value)
    data = value.encode() if isinstance(value, str) else value
    return varint(number << 3 | 2) + varint(len(data)) + data


def chunk(name, md5, offset, size, size_decompressed):
    return b"".join((field(1, name), field(2, md5), field(3, offset), field(4, size), field(5, size_decompressed),
                     field(6, 18136238659115417600), field(7, "extra-hash")))  # Fields Fufu's model ignores.


def asset(name, size, md5, chunks=(), kind=0):
    body = field(1, name) + b"".join(field(2, c) for c in chunks) + field(4, size) + field(5, md5)
    return body + (field(3, kind) if kind else b"")


def build_manifest(*assets):
    return b"".join(field(1, a) for a in assets)


GAME = b"game binary"
MD5 = hashlib.md5(GAME).hexdigest()


def test_manifest_decodes_files_chunks_and_skips_unknown_fields():
    data = build_manifest(
        asset("GameAssembly.dll", len(GAME), MD5.upper(), [chunk("c1", "AB", 0, 5, 11)]),
        asset("NexusAnima_Data", 0, "", kind=64),
    )
    files = manifest.parse(data)
    assert files[0] == manifest.Asset("GameAssembly.dll", (manifest.Chunk("c1", "ab", 0, 5, 11),), len(GAME), MD5)
    assert files[1].is_directory


@pytest.mark.parametrize("name", ["../evil.dll", "/abs.dll", "a/../../b", ""])
def test_manifest_rejects_paths_outside_the_game_folder(name):
    with pytest.raises(manifest.ManifestError):
        manifest.parse(build_manifest(asset(name, 1, "x")))


def test_manifest_rejects_truncated_data():
    with pytest.raises(manifest.ManifestError):
        manifest.parse(build_manifest(asset("a.dll", 1, "x"))[:-2])


# ── API ───────────────────────────────────────────────────────────────────────────────────────────

def reply(data=None, status=200, content=b""):
    return SimpleNamespace(status_code=status, json=lambda: {"retcode": 0, "data": data}, content=content)


def test_branches_build_and_plugins_are_parsed():
    server = servers.CN
    game = {"id": server.game_id, "biz": "abc_cn"}
    responses = {
        "getGameBranches": {"game_branches": [{"game": game, "main": {
            "package_id": "pkg", "password": "key", "branch": "main", "tag": "0.75.0"}, "pre_download": None}]},
        "getBuild": {"tag": "0.75.0", "build_id": "b1", "manifests": [{
            "category_name": "game", "matching_field": "game",
            "manifest": {"id": "manifest_1", "checksum": "ABC"},
            "manifest_download": {"url_prefix": "https://cdn.example/manifests", "compression": 1},
            "chunk_download": {"url_prefix": "https://cdn.example/chunks/", "compression": 1},
            "stats": {"file_count": "620", "chunk_count": "16059", "uncompressed_size": "100", "compressed_size": "90"}},
            {"manifest": {"id": "bad"}, "manifest_download": {"url_prefix": "http://insecure"}}]},
        "getGamePlugins": {"plugin_releases": [{"game": game, "plugins": [{
            "plugin_id": "pWnk4DJi2z", "version": "1.0.4",
            "plugin_pkg": {"url": "https://cdn.example/Patch_CB.zip", "md5": "F00", "size": "85215773",
                           "validation": json.dumps([{"path": "GameAssembly.dll", "md5": "D1", "size": "147862312"}])}}]}]},
    }
    get = Mock(side_effect=lambda url, params=None, timeout=None: reply(responses[url.rsplit("/", 1)[1]]))
    main, pre = api.get_branches(server, get=get)
    assert main == api.Branch("pkg", "key", "main", "0.75.0") and pre is None
    build = api.get_build(server, main, get=get)
    game_manifest = build.manifest()
    assert build.tag == "0.75.0" and len(build.manifests) == 1  # The insecure entry is dropped.
    assert game_manifest.manifest_url == "https://cdn.example/manifests/manifest_1"
    assert game_manifest.chunk_url("c1") == "https://cdn.example/chunks/c1"
    assert (game_manifest.file_count, game_manifest.size, game_manifest.manifest_md5) == (620, 100, "abc")
    plugin, = api.get_plugins(server, get=get)
    assert plugin.files == (api.PluginFile("GameAssembly.dll", "d1", 147862312),)


def test_requests_retry_a_bounded_number_of_times(monkeypatch):
    get = Mock(side_effect=OSError("offline"))
    with pytest.raises(api.SophonError, match="offline"):
        api._request(get, "https://x/getBuild", sleep=lambda _: None)
    assert get.call_count == api.ATTEMPTS


def test_manifest_download_checks_the_decompressed_md5():
    data = build_manifest(asset("a.dll", 1, "x"))
    item = api.BuildManifest("game", "game", "m", hashlib.md5(data).hexdigest(), "https://cdn/m", False,
                             "https://cdn/c", False, 1, 1, 1, 1)
    assert api.download_manifest(item, get=lambda url, params=None, timeout=None: reply(content=data)) == data
    wrong = api.BuildManifest(*[*item.__dict__.values()][:3], "0" * 32, *[*item.__dict__.values()][4:])
    with pytest.raises(api.SophonError, match="checksum"):
        api.download_manifest(wrong, get=lambda url, params=None, timeout=None: reply(content=data))


# ── Local state and verify ────────────────────────────────────────────────────────────────────────

def write_install(folder):
    (folder / "NexusAnima_Data").mkdir()
    (folder / "GameAssembly.dll").write_bytes(GAME)
    (folder / "NexusAnima_Data" / "level0").write_bytes(b"x" * 10)
    (folder / "config.ini").write_text(
        "[General]\ngame_version=0.75.0\nplugin_pWnk4DJi2z_version=1.0.4\ncps=mihoyo\n", encoding="utf-8")
    (folder / "pkg_version").write_text(
        json.dumps({"remoteName": "GameAssembly.dll", "md5": "OLD", "fileSize": 3}) + "\n", encoding="utf-8")


def test_install_state_and_plugins_overlay_the_base_build(tmp_path):
    write_install(tmp_path)
    state = local.read_state(str(tmp_path))
    assert state.version == "0.75.0" and state.plugins == {"pWnk4DJi2z": "1.0.4"}
    assert state.pkg_version == {"GameAssembly.dll": ("old", 3)}
    assets = (manifest.Asset("GameAssembly.dll", (), 3, "old"), manifest.Asset("NexusAnima_Data", (), 0, "", 64))
    plugin = api.Plugin("pWnk4DJi2z", "1.0.4", "https://x", "", 0, (api.PluginFile("GameAssembly.dll", MD5, len(GAME)),))
    expected = local.expected_files(assets, (plugin,))
    assert list(expected) == ["GameAssembly.dll"]  # Directories aren't files to check.
    assert expected["GameAssembly.dll"] == local.Expected("GameAssembly.dll", MD5, len(GAME), "plugin:pWnk4DJi2z")


def test_verify_quick_and_full(tmp_path):
    write_install(tmp_path)
    expected = {
        "GameAssembly.dll": local.Expected("GameAssembly.dll", MD5, len(GAME), "base"),
        "NexusAnima_Data/level0": local.Expected("NexusAnima_Data/level0", "0" * 32, 10, "base"),
        "missing.dll": local.Expected("missing.dll", "", 5, "base"),
        "big.dll": local.Expected("big.dll", "", 1, "base"),
        "../outside.dll": local.Expected("../outside.dll", "", 1, "base"),
    }
    (tmp_path / "big.dll").write_bytes(b"12")
    quick = verify.verify(str(tmp_path), expected)
    assert {(p.path, p.kind) for p in quick.problems} == {("missing.dll", "missing"), ("big.dll", "size"),
                                                           ("../outside.dll", "missing")}
    assert quick.checked == quick.total and not quick.ok
    seen = []
    full = verify.verify(str(tmp_path), expected, full=True, progress=lambda done, total: seen.append((done, total)))
    assert ("NexusAnima_Data/level0", "content") in {(p.path, p.kind) for p in full.problems}
    assert "GameAssembly.dll" not in {p.path for p in full.problems}
    assert seen and seen[-1][0] == seen[-1][1]
    assert full.repair_bytes == 10 + 5 + 1 + 1


def test_verify_can_be_cancelled(tmp_path):
    write_install(tmp_path)
    expected = {"GameAssembly.dll": local.Expected("GameAssembly.dll", MD5, len(GAME), "base")}
    result = verify.verify(str(tmp_path), expected, full=True, cancelled=lambda: True)
    assert result.cancelled and not result.ok


def test_compressed_manifest_uses_the_built_in_zstd():
    try:
        from compression import zstd
    except ImportError:
        from backports import zstd
    data = build_manifest(asset("a.dll", 1, "x"))
    item = api.BuildManifest("game", "game", "m", hashlib.md5(data).hexdigest(), "https://cdn/m", True,
                             "https://cdn/c", True, 1, 1, 1, 1)
    packed = zstd.compress(data)
    assert api.download_manifest(item, get=lambda url, params=None, timeout=None: reply(content=packed)) == data
