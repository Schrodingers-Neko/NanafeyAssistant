import hashlib
import io
import os
import zipfile
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from module.hna import game_files, servers
from module.hna.sophon import api, manifest, update

try:
    from compression import zstd
except ImportError:
    from backports import zstd

CHUNKS = {"a1": b"AAAA-one|", "a2": b"AAAA-two|", "b1": b"old B", "b2": b"new B!", "c1": b"CCCC"}
PLUGIN_OLD, PLUGIN_NEW = b"patched v1", b"patched v2!"
CONFIG = "[General]\r\ngame_version=1.0.0\r\nchannel=1\r\ncps=mihoyo\r\nplugin_other_version=9\r\n"


def md5(data):
    return hashlib.md5(data).hexdigest()


def asset(name, *names):
    data, chunks, offset = b"", [], 0
    for chunk_name in names:
        part = CHUNKS[chunk_name]
        chunks.append(manifest.Chunk(chunk_name, md5(part), offset, len(part), len(part)))
        data += part
        offset += len(part)
    return manifest.Asset(name, tuple(chunks), len(data), md5(data)), data


def builds():
    a, a_data = asset("A.dll", "a1", "a2")
    old_b, old_b_data = asset("Data/B", "b1")
    c, c_data = asset("Data/C", "c1")
    new_b, new_b_data = asset("Data/B", "a2", "b2")   # a2 also sits inside A.dll
    d, d_data = asset("Data/D", "c1")                  # c1 sits inside Data/C, which the new build drops
    old = (a, old_b, c)
    new = (a, new_b, d)
    contents = {"A.dll": a_data, "Data/B": new_b_data, "Data/D": d_data}
    old_contents = {"A.dll": a_data, "Data/B": old_b_data, "Data/C": c_data}
    return old, new, contents, old_contents


def plugin(data, version):
    package = io.BytesIO()
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("GameAssembly.dll", data)
    package = package.getvalue()
    url = f"https://cdn/Patch_{version}.zip"
    return api.Plugin("pWnk4DJi2z", version, url, md5(package), len(package),
                      (api.PluginFile("GameAssembly.dll", md5(data), len(data)),)), {url: package}


BUILD = api.BuildManifest("game", "game", "m", "", "https://cdn/m", True, "https://cdn/chunks", True, 3, 4, 0, 0)


def server(extra=None, fail=()):
    responses = {f"https://cdn/chunks/{name}": zstd.compress(data) for name, data in CHUNKS.items()}
    responses.update(extra or {})

    def get(url, timeout=None):
        if url in fail:
            return SimpleNamespace(status_code=200, content=b"corrupt")
        return SimpleNamespace(status_code=200, content=responses[url])
    return Mock(side_effect=get)


def installed(tmp_path):
    old, new, contents, old_contents = builds()
    game = tmp_path / "game"
    for path, data in old_contents.items():
        (game / path).parent.mkdir(parents=True, exist_ok=True)
        (game / path).write_bytes(data)
    (game / "GameAssembly.dll").write_bytes(PLUGIN_OLD)
    (game / "config.ini").write_bytes(CONFIG.encode())
    (game / "Data" / "user.txt").write_bytes(b"not ours")
    old_md5 = {item.name: item.md5 for item in old}
    return game, old, new, contents, old_md5


def snapshot(folder):
    return {str(path.relative_to(folder)).replace("\\", "/"): path.read_bytes()
            for path in folder.rglob("*") if path.is_file()}


def downloaded(get):
    return sorted(call.args[0].rsplit("/", 1)[1] for call in get.call_args_list)


def test_update_reuses_local_chunks_swaps_files_and_records_the_version(tmp_path):
    game, old, new, contents, old_md5 = installed(tmp_path)
    new_plugin, package = plugin(PLUGIN_NEW, "1.0.5")
    get = server(package)
    stages = []
    result = update.update(str(game), new, BUILD, (new_plugin,), version="1.1.0", old_md5=old_md5, old_assets=old,
                           cache=str(tmp_path / "cache"), get=get,
                           progress=lambda stage, *_: stages.append(stage))
    assert result.ok, result
    assert downloaded(get) == ["Patch_1.0.5.zip", "b2"]  # a2 and c1 came from the old files.
    for path, data in contents.items():
        assert (game / path).read_bytes() == data
    assert (game / "GameAssembly.dll").read_bytes() == PLUGIN_NEW
    assert not (game / "Data" / "C").exists() and result.removed == ["Data/C"]
    assert (game / "Data" / "user.txt").read_bytes() == b"not ours"  # Files the build never had stay.
    assert (game / "config.ini").read_bytes().decode() == (
        "[General]\r\ngame_version=1.1.0\r\nchannel=1\r\ncps=mihoyo\r\nplugin_other_version=9\r\n"
        "plugin_pWnk4DJi2z_version=1.0.5\r\n")
    assert not (game / update.STAGING).exists() and not (tmp_path / "cache").exists()
    assert stages[-1] == "apply" and "download" in stages


def test_a_failed_download_or_swap_leaves_the_old_version_intact(tmp_path, monkeypatch):
    game, old, new, _contents, old_md5 = installed(tmp_path)
    before = snapshot(game)
    new_plugin, package = plugin(PLUGIN_NEW, "1.0.5")
    broken = update.update(str(game), new, BUILD, (new_plugin,), version="1.1.0", old_md5=old_md5,
                           old_assets=old, cache=str(tmp_path / "cache"), get=server(package, fail={"https://cdn/chunks/b2"}))
    assert not broken.ok and "b2" in broken.failed["Data/B"]
    assert snapshot(game) == before

    real_replace, calls = os.replace, []

    def flaky_replace(source, target):
        calls.append(target)
        if str(target).endswith("config.ini") and calls.count(target) == 1:
            raise PermissionError("in use")  # The last file to go in fails: everything before is undone.
        return real_replace(source, target)

    monkeypatch.setattr(update.os, "replace", flaky_replace)
    rolled_back = update.update(str(game), new, BUILD, (new_plugin,), version="1.1.0", old_md5=old_md5,
                                old_assets=old, cache=str(tmp_path / "cache"), get=server(package))
    assert rolled_back.error == "swap_failed" and not rolled_back.updated
    monkeypatch.setattr(update.os, "replace", real_replace)
    assert snapshot(game) == before
    assert not (game / update.STAGING).exists()


def test_cancel_keeps_downloaded_chunks_for_the_next_try_and_space_is_checked(tmp_path):
    game, old, new, _contents, old_md5 = installed(tmp_path)
    before = snapshot(game)
    cache = tmp_path / "cache"
    get = server()
    stop = {"now": False}

    def progress(stage, done, total, fetched):
        if stage == "download" and fetched:
            stop["now"] = True  # Pause right after the first download.

    paused = update.update(str(game), new, BUILD, (), version="1.1.0", old_md5=old_md5, old_assets=old,
                           cache=str(cache), get=get, workers=1, progress=progress, cancelled=lambda: stop["now"])
    assert paused.cancelled and snapshot(game) == before
    assert (cache / "b2").is_file()

    get.reset_mock()
    resumed = update.update(str(game), new, BUILD, (), version="1.1.0", old_md5=old_md5, old_assets=old,
                            cache=str(cache), get=get)
    assert resumed.ok and get.call_count == 0

    game2, old, new, _contents, old_md5 = installed(tmp_path / "second")
    full = update.update(str(game2), new, BUILD, (), version="1.1.0", old_md5=old_md5, old_assets=old,
                         cache=str(tmp_path / "cache2"), get=server(), free_space=lambda _: SimpleNamespace(free=1))
    assert full.error == "no_space"


def test_without_the_old_manifest_files_are_checked_by_content(tmp_path):
    game, _old, new, contents, _old_md5 = installed(tmp_path)
    plan = update.plan_update(str(game), new, ())
    assert plan.keep == ["A.dll"] and [item.path for item in plan.build] == ["Data/B", "Data/D"]
    assert plan.remove == []  # Nothing is removed without a record of what the old build had.
    get = server()
    result = update.update(str(game), new, BUILD, (), version="1.1.0", cache=str(tmp_path / "cache"), get=get)
    assert result.ok and downloaded(get) == ["b2", "c1"]  # a2 still comes from the kept A.dll.
    for path, data in contents.items():
        assert (game / path).read_bytes() == data


def test_predownload_fetches_only_what_the_update_will_need(tmp_path):
    game, old, new, _contents, old_md5 = installed(tmp_path)
    before = snapshot(game)
    cache = tmp_path / "cache"
    get = server()
    result = update.predownload(str(game), new, BUILD, old_md5=old_md5, old_assets=old, cache=str(cache), get=get)
    assert result.ok and downloaded(get) == ["b2"] and snapshot(game) == before
    get.reset_mock()
    assert update.update(str(game), new, BUILD, (), version="1.1.0", old_md5=old_md5, old_assets=old,
                         cache=str(cache), get=get).ok
    assert get.call_count == 0


@pytest.mark.parametrize("text, expected", [
    ("[General]\r\ngame_version=1\r\n\r\n[Other]\r\nx=1\r\n",
     "[General]\r\ngame_version=2\r\nplugin_p_version=3\r\n\r\n[Other]\r\nx=1\r\n"),
    ("[General]\ngame_version=1\nplugin_p_version=1", "[General]\ngame_version=2\nplugin_p_version=3\n"),
    ("", "[General]\r\ngame_version=2\r\nplugin_p_version=3\r\n"),
])
def test_config_keeps_every_other_line(text, expected):
    assert update.updated_config(text, "2", {"p": "3"}) == expected


def test_status_compares_versions_and_plugins():
    status = game_files.Status("f", servers.CN, "0.75.0", "0.75.0")
    assert not status.update_available and not status.predownload_available
    assert game_files.Status("f", servers.CN, "0.75.0", "0.76.0").update_available
    assert not game_files.Status("f", servers.CN, "0.76.0", "0.75.0").update_available
    assert game_files.Status("f", servers.CN, "", "0.75.0").update_available
    assert game_files.Status("f", servers.CN, "0.75.0", "0.75.0", outdated_plugins=("p",)).update_available
    assert game_files.Status("f", servers.CN, "0.75.0", "0.75.0", "0.76.0").predownload_available
    assert game_files.version_key("0.10.0") > game_files.version_key("0.9.9")


def test_installed_records_fall_back_to_pkg_version(tmp_path, monkeypatch):
    (tmp_path / "config.ini").write_text("[General]\ngame_version=0.74.0\n")
    (tmp_path / "pkg_version").write_text('{"remoteName": "A.dll", "md5": "abc", "fileSize": 3}\n')
    _old, new, _contents, _old_md5 = builds()
    remote = game_files.Remote(servers.CN, api.Branch("p", "k", "main", "0.75.0"),
                               api.Build("0.75.0", "b", (BUILD,)), BUILD, new, ())

    def no_old_build(*_args, **_kwargs):
        raise api.SophonError("gone")

    monkeypatch.setattr(game_files, "fetch_remote", no_old_build)
    assert game_files.installed_records(str(tmp_path), remote) == ({"A.dll": "abc"}, ())
    (tmp_path / "config.ini").write_text("[General]\ngame_version=0.75.0\n")
    old_md5, assets = game_files.installed_records(str(tmp_path), remote)
    assert assets == new and old_md5["Data/B"] == new[1].md5


def test_game_folder_needs_the_game_exe(tmp_path):
    exe = tmp_path / "NexusAnima.exe"
    config = SimpleNamespace(get_value=lambda key: str(exe))
    assert game_files.game_folder(config) is None
    exe.write_bytes(b"")
    assert game_files.game_folder(config) == str(tmp_path)


def test_a_game_started_during_the_download_stops_the_update_before_the_swap(tmp_path):
    game, old, new, _contents, old_md5 = installed(tmp_path)
    before = snapshot(game)
    cache = tmp_path / "cache"
    result = update.update(str(game), new, BUILD, (), version="1.1.0", old_md5=old_md5, old_assets=old,
                           cache=str(cache), get=server(), refuse=lambda: "game_running")
    assert result.error == "game_running" and not result.updated
    assert snapshot(game) == before and (cache / "b2").is_file()  # Downloads are kept for the next try.


# ── Download settings: threads, speed limit, cache location ─────────────────────────────────────────

class _Config(dict):
    def get_value(self, key, default=None):
        return self.get(key, default)


def test_download_settings_are_read_safely(tmp_path):
    read = game_files.download_settings
    assert read(_Config()) == game_files.DownloadSettings(8, 0, "")
    assert read(_Config(download_threads=99, download_speed_limit=5, download_cache_dir=str(tmp_path))) == \
        game_files.DownloadSettings(32, 5 * 1024 * 1024, str(tmp_path))
    assert read(_Config(download_threads="x", download_speed_limit=-3, download_cache_dir="relative")) == \
        game_files.DownloadSettings(8, 0, "")


def test_a_chosen_cache_gets_one_folder_per_game_and_falls_back_when_unusable(tmp_path, monkeypatch):
    game_a, game_b = tmp_path / "A", tmp_path / "B"
    root = tmp_path / "cache"
    a = game_files.cache_folder(str(game_a), str(root))
    assert os.path.dirname(a) == str(root) and a != game_files.cache_folder(str(game_b), str(root))
    assert game_files.cache_folder(str(game_a)) == os.path.join(str(game_a), game_files.CACHE)
    settings = game_files.DownloadSettings(4, 0, str(root))
    assert game_files._cache_for(str(game_a), settings) == a and os.path.isdir(a)
    blocked = tmp_path / "file"
    blocked.write_text("not a folder")
    fallback = game_files._cache_for(str(game_a), game_files.DownloadSettings(4, 0, str(blocked)))
    assert fallback == os.path.join(str(game_a), game_files.CACHE)


def test_update_gets_the_threads_and_a_limited_download(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(game_files, "ensure_idle", lambda: None)
    monkeypatch.setattr(game_files, "installed_records", lambda folder, remote, get=None: ({}, ()))
    monkeypatch.setattr(game_files.update, "update",
                        lambda *args, **kwargs: seen.update(kwargs) or update.UpdateResult(version="1"))
    remote = SimpleNamespace(assets=(), manifest=None, plugins=(), version="1")
    settings = game_files.DownloadSettings(3, 2 * 1024 * 1024, str(tmp_path / "cache"))
    game_files.run_update(str(tmp_path / "game"), remote, settings=settings)
    assert seen["workers"] == 3 and seen["get"].limiter.rate == 2 * 1024 * 1024
    assert seen["cache"].startswith(str(tmp_path / "cache"))
    game_files.run_update(str(tmp_path / "game"), remote)
    assert seen["workers"] == game_files.DEFAULT_THREADS and seen["get"] is None


def test_the_rate_limiter_keeps_threads_under_the_limit():
    from module.hna.sophon.throttle import RateLimiter
    clock = {"now": 0.0}
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        clock["now"] += seconds

    limiter = RateLimiter(1000, clock=lambda: clock["now"], sleep=sleep)
    assert limiter.take(1000)          # A full second's worth is there at the start.
    assert limiter.take(500)           # Then it has to wait about half a second.
    assert 0.45 <= sum(slept) <= 0.55
    assert not limiter.take(1000, cancelled=lambda: True)  # Cancel doesn't wait it out.


def test_limited_get_streams_and_returns_a_response():
    from module.hna.sophon.throttle import limited_get
    body = b"x" * 200_000
    closed = []
    fake = SimpleNamespace(status_code=200, iter_content=lambda size: (body[i:i + size] for i in range(0, len(body), size)),
                           close=lambda: closed.append(True))
    get = limited_get(10 ** 9, base=lambda url, params=None, timeout=None, stream=False: fake)
    response = get("https://cdn/chunk", timeout=5)
    assert response.status_code == 200 and response.content == body and closed == [True]


def test_space_is_checked_per_disk_when_the_cache_is_elsewhere(tmp_path, monkeypatch):
    free = {"game": 100, "cache": 1000}
    space = lambda path: SimpleNamespace(free=free["cache" if "cache" in str(path) else "game"])  # noqa: E731
    monkeypatch.setattr(update, "SPACE_MARGIN", 0)
    monkeypatch.setattr(update, "_same_disk", lambda a, b: False)
    assert update._room(tmp_path / "game", tmp_path / "cache", 90, 900, space)
    assert not update._room(tmp_path / "game", tmp_path / "cache", 101, 10, space)
    monkeypatch.setattr(update, "_same_disk", lambda a, b: True)
    assert not update._room(tmp_path / "game", tmp_path / "cache", 90, 900, space)


# ── Fresh install ───────────────────────────────────────────────────────────────────────────────────

def _remote(assets, plugins):
    return game_files.Remote(servers.CN, None, api.Build("2.0.0", "b", (BUILD,)), BUILD, assets, plugins)


def test_install_states_of_a_chosen_folder(tmp_path):
    state = game_files.install_state
    assert state("relative") == "invalid" and state(str(tmp_path / "new")) == "new"
    (tmp_path / "empty").mkdir()
    assert state(str(tmp_path / "empty")) == "new"
    (tmp_path / "busy").mkdir()
    (tmp_path / "busy" / "photo.jpg").write_bytes(b"x")
    assert state(str(tmp_path / "busy")) == "not_empty"
    (tmp_path / "game").mkdir()
    (tmp_path / "game" / "NexusAnima.exe").write_bytes(b"x")
    assert state(str(tmp_path / "game")) == "installed"
    (tmp_path / "busy" / game_files.INSTALL_MARKER).write_text("1.0")
    assert state(str(tmp_path / "busy")) == "resume"


def test_install_downloads_everything_without_keeping_chunks_and_writes_config(tmp_path):
    _old, new, contents, _ = builds()
    patch, extra = plugin(PLUGIN_NEW, "2")
    get = server(extra)
    folder = tmp_path / "Nexus Anima"
    settings = game_files.DownloadSettings(2, 0, str(tmp_path / "cache"))
    result = game_files.run_install(str(folder), _remote(new, (patch,)), get=get, settings=settings)
    assert result.ok and result.failed == {} and result.version == "2.0.0"
    files = snapshot(folder)
    assert {path: files[path] for path in contents} == contents and files["GameAssembly.dll"] == PLUGIN_NEW
    config = files["config.ini"].decode()
    assert "channel=1" in config and "cps=mihoyo" in config and "plugin_pWnk4DJi2z_version=2" in config
    assert game_files.INSTALL_MARKER not in files and game_files.install_state(str(folder)) != "resume"
    cache = tmp_path / "cache"
    assert not any(path.is_file() and path.name in CHUNKS for path in cache.rglob("*"))  # No chunk kept.


def test_a_stopped_install_resumes_with_the_files_it_finished(tmp_path):
    _old, new, contents, _ = builds()
    folder = tmp_path / "game"
    calls = {"n": 0}

    def stop_after_first_file():
        return calls["n"] >= 1

    get = server()
    original = get.side_effect

    def counting(url, timeout=None):
        response = original(url, timeout=timeout)
        calls["n"] += 1
        return response
    get.side_effect = counting
    first = game_files.run_install(str(folder), _remote(new, ()), get=get, cancelled=stop_after_first_file)
    assert first.cancelled and game_files.install_state(str(folder)) == "resume"
    done = set(first.repaired)
    get2 = server()
    second = game_files.run_install(str(folder), _remote(new, ()), get=get2)
    assert second.ok and not done & set(second.repaired)  # Finished files weren't downloaded again.
    assert {path: snapshot(folder)[path] for path in contents} == contents


def test_install_refuses_a_folder_with_other_files_and_checks_space(tmp_path):
    _old, new, _contents, _ = builds()
    busy = tmp_path / "busy"
    busy.mkdir()
    (busy / "photo.jpg").write_bytes(b"x")
    assert game_files.run_install(str(busy), _remote(new, ())).error == "not_empty"
    full = game_files.run_install(str(tmp_path / "small"), _remote(new, ()), get=server(),
                                  free_space=lambda path: SimpleNamespace(free=10))
    assert full.error == "no_space" and game_files.install_state(str(tmp_path / "small")) == "resume"
