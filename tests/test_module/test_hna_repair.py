import hashlib
import io
import zipfile
from types import SimpleNamespace
from unittest.mock import Mock

from module.hna.sophon import api, local, manifest, repair
from module.hna.sophon.verify import Problem

try:
    from compression import zstd
except ImportError:
    from backports import zstd

PART1, PART2 = b"first half|", b"second half"
GAME = PART1 + PART2
PLUGIN_FILE = b"patched GameAssembly"


def md5(data):
    return hashlib.md5(data).hexdigest()


def build():
    chunks = (manifest.Chunk("c1", md5(PART1), 0, 0, len(PART1)),
              manifest.Chunk("c2", md5(PART2), len(PART1), 0, len(PART2)))
    asset = manifest.Asset("NexusAnima_Data/level1", chunks, len(GAME), md5(GAME))
    build_manifest = api.BuildManifest("game", "game", "m", "", "https://cdn/m", True, "https://cdn/chunks", True,
                                       1, 2, len(GAME), 0)
    package = io.BytesIO()
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("GameAssembly.dll", PLUGIN_FILE)
    package = package.getvalue()
    plugin = api.Plugin("pWnk4DJi2z", "1.0.4", "https://cdn/Patch_CB.zip", md5(package), len(package),
                        (api.PluginFile("GameAssembly.dll", md5(PLUGIN_FILE), len(PLUGIN_FILE)),))
    responses = {"https://cdn/chunks/c1": zstd.compress(PART1), "https://cdn/chunks/c2": zstd.compress(PART2),
                 "https://cdn/Patch_CB.zip": package}
    return asset, build_manifest, plugin, responses


def server(responses, fail=()):
    def get(url, timeout=None):
        if url in fail:
            return SimpleNamespace(status_code=200, content=b"corrupt")
        return SimpleNamespace(status_code=200, content=responses[url])
    return Mock(side_effect=get)


def problems_for(asset, plugin):
    return [Problem(asset.name, "missing", local.Expected(asset.name, asset.md5, asset.size, "base")),
            Problem("GameAssembly.dll", "content",
                    local.Expected("GameAssembly.dll", plugin.files[0].md5, plugin.files[0].size,
                                   f"plugin:{plugin.plugin_id}"))]


def test_repairs_base_files_from_chunks_and_plugin_files_from_the_package(tmp_path):
    game, cache = tmp_path / "game", tmp_path / "cache"
    game.mkdir()
    (game / "GameAssembly.dll").write_bytes(b"broken")
    asset, build_manifest, plugin, responses = build()
    get = server(responses)
    seen = []
    result = repair.repair(str(game), problems_for(asset, plugin), (asset,), build_manifest, (plugin,),
                           cache=str(cache), get=get, progress=lambda done, total: seen.append(done))
    assert result.ok and sorted(result.repaired) == ["GameAssembly.dll", "NexusAnima_Data/level1"]
    assert (game / "NexusAnima_Data" / "level1").read_bytes() == GAME
    assert (game / "GameAssembly.dll").read_bytes() == PLUGIN_FILE
    assert not (game / repair.STAGING).exists()

    get.reset_mock()
    (game / "NexusAnima_Data" / "level1").unlink()
    again = repair.repair(str(game), problems_for(asset, plugin)[:1], (asset,), build_manifest, (plugin,),
                          cache=str(cache), get=get)
    assert again.ok and get.call_count == 0  # Chunks come from the cache the second time.


def test_corrupt_downloads_are_retried_then_reported_without_touching_the_file(tmp_path):
    game = tmp_path / "game"
    game.mkdir()
    (game / "GameAssembly.dll").write_bytes(b"broken")
    asset, build_manifest, plugin, responses = build()
    get = server(responses, fail={"https://cdn/chunks/c2", "https://cdn/Patch_CB.zip"})
    result = repair.repair(str(game), problems_for(asset, plugin), (asset,), build_manifest, (plugin,),
                           cache=str(tmp_path / "cache"), get=get)
    assert set(result.failed) == {"NexusAnima_Data/level1", "GameAssembly.dll"}
    assert "c2" in result.failed["NexusAnima_Data/level1"]  # Names the damaged chunk.
    assert sum(1 for call in get.call_args_list if call.args[0].endswith("c2")) == repair.ATTEMPTS
    assert (game / "GameAssembly.dll").read_bytes() == b"broken"  # Unchanged.
    assert not (game / "NexusAnima_Data" / "level1").exists() and not (game / repair.STAGING).exists()


def test_not_enough_space_and_cancel_leave_the_folder_alone(tmp_path):
    game = tmp_path / "game"
    game.mkdir()
    asset, build_manifest, plugin, responses = build()
    full = repair.repair(str(game), problems_for(asset, plugin), (asset,), build_manifest, (plugin,),
                         cache=str(tmp_path / "cache"), get=server(responses),
                         free_space=lambda _: SimpleNamespace(free=10))
    assert set(full.failed.values()) == {"no_space"} and not full.repaired
    cancelled = repair.repair(str(game), problems_for(asset, plugin), (asset,), build_manifest, (plugin,),
                              cache=str(tmp_path / "cache"), get=server(responses), cancelled=lambda: True)
    assert cancelled.cancelled and not cancelled.repaired
    assert list(game.iterdir()) == []


def test_refuses_while_the_game_or_unlocker_runs(monkeypatch):
    import psutil
    processes = [SimpleNamespace(info={"name": "NexusAnima.exe"})]
    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: processes)
    assert repair.refuse_reason() == "game_running"
    processes[0] = SimpleNamespace(info={"name": "HNAUnlocker.exe"})
    assert repair.refuse_reason() == "unlocker_running"
    processes[0] = SimpleNamespace(info={"name": "explorer.exe"})
    assert repair.refuse_reason() == ""
