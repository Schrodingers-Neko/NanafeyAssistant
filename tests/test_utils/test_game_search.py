import os
import sys
from types import SimpleNamespace

import pytest

from utils import game_search


@pytest.fixture
def client(tmp_path):
    launcher = tmp_path / "Nexus Anima"
    exe = launcher / "games" / "NexusAnima Game" / "NexusAnima.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    (launcher / "launcher.exe").write_bytes(b"")
    return SimpleNamespace(exe=str(exe), launcher=str(launcher / "launcher.exe"))


class FakeConfig:
    def __init__(self, **values):
        self.values = values

    def __getattr__(self, name):
        return self.values[name]

    def set_value(self, key, value):
        self.values[key] = value


def test_detect_game_path_saves_first_installed_client(client, monkeypatch):
    monkeypatch.setattr(game_search, "_installed", lambda: [client.exe])
    config = FakeConfig(game_path=r"C:\missing\NexusAnima.exe")
    game_search.detect_game_path(config)
    assert config.game_path == os.path.abspath(client.exe)
    monkeypatch.setattr(game_search, "_installed", lambda: pytest.fail("existing path must not be replaced"))
    game_search.detect_game_path(config)


def test_detect_launcher_path_uses_the_launcher_folder(client):
    config = FakeConfig(game_path=client.exe, launcher_path=r"C:\missing\launcher.exe")
    assert game_search.detect_launcher_path(config) is True
    assert config.launcher_path == os.path.abspath(client.launcher)
    assert game_search.detect_launcher_path(config) is None
    assert game_search.detect_launcher_path(FakeConfig(game_path="", launcher_path="")) is False


@pytest.mark.skipif(sys.platform != "win32", reason="search only runs on Windows")
def test_search_dedups_filters_and_keeps_source_order(client, tmp_path, monkeypatch):
    other = tmp_path / "StarRail.exe"
    other.write_bytes(b"")
    monkeypatch.setattr(game_search, "_running_paths", lambda: iter([client.exe.upper(), str(other)]))

    def broken():
        raise OSError("registry unavailable")

    monkeypatch.setattr(game_search, "_installed", broken)
    found = game_search.search_games(client.exe)
    assert [(f.path, f.source) for f in found] == [(os.path.abspath(client.exe), "configured")]
    monkeypatch.setattr(game_search, "_installed", lambda: [client.exe])
    assert [f.source for f in game_search.search_games("")] == ["running"]


def test_search_is_empty_off_windows(monkeypatch):
    monkeypatch.setattr(game_search.sys, "platform", "linux")
    assert game_search.search_games("anything") == []
    assert game_search.epic_managed("NexusAnima.exe") is False
