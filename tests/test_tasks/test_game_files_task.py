from types import SimpleNamespace

import pytest

from module.hna import content, game_files, servers
from module.hna.sophon.update import PredownloadResult, UpdateResult
from tasks.game import files


def config(**values):
    return SimpleNamespace(get_value=lambda key, default=None: values.get(key, default))


def status(installed="0.75.0", latest="0.76.0", pre=""):
    return game_files.Status("C:/Game", servers.CN, installed, latest, pre)


@pytest.fixture
def notes(monkeypatch):
    sent = []
    monkeypatch.setattr(files.notif, "notify", lambda content="", level=None, **kw: sent.append((content, level)))
    monkeypatch.setattr(game_files, "game_folder", lambda config: "C:/Game")
    monkeypatch.setattr(game_files, "fetch_remote", lambda server, branch, **kw: "remote")
    return sent


def test_update_game_reports_each_outcome(monkeypatch, notes):
    monkeypatch.setattr(game_files, "check", lambda config: (status("0.76.0", "0.76.0"), "main", None))
    assert files.update_game(config()) == "up_to_date" and not notes

    monkeypatch.setattr(game_files, "check", lambda config: (status(), "main", None))
    seen = {}

    def run_update(folder, remote, *, progress, cancelled, settings=None):
        seen["remote"], seen["cancelled"] = remote, cancelled()
        progress("download", 1, 2, 1)
        return UpdateResult(version="0.76.0")

    monkeypatch.setattr(game_files, "run_update", run_update)
    assert files.update_game(config()) == "updated"
    assert seen == {"remote": "remote", "cancelled": False}
    assert [text for text, _ in notes] == ["发现游戏更新 0.75.0 → 0.76.0，开始下载", "游戏已更新到 0.76.0"]

    monkeypatch.setattr(game_files, "run_update", lambda *a, **k: UpdateResult(version="0.76.0", error="no_space"))
    assert files.update_game(config()) == "failed"
    assert files.BUSY_TEXT["no_space"] in notes[-1][0] and notes[-1][1] == files.NotificationLevel.ERROR


def test_the_time_limit_stops_the_update_and_keeps_the_run_going(monkeypatch, notes):
    monkeypatch.setattr(game_files, "check", lambda config: (status(), "main", None))

    def run_update(folder, remote, *, progress, cancelled, settings=None):
        assert cancelled()  # The limit has passed already.
        return UpdateResult(version="0.76.0", cancelled=True)

    monkeypatch.setattr(game_files, "run_update", run_update)
    assert files.update_game(config(), limit=-1) == "unfinished"
    assert "下次运行时继续" in notes[-1][0]


def test_problems_never_escape(monkeypatch, notes):
    def offline(config):
        raise game_files.api.SophonError("offline")

    monkeypatch.setattr(game_files, "check", offline)
    assert files.update_game(config()) == "failed" and not notes

    monkeypatch.setattr(game_files, "check", lambda config: (status(), "main", None))

    def busy(*args, **kwargs):
        raise game_files.Busy("files_busy")

    monkeypatch.setattr(game_files, "run_update", busy)
    assert files.update_game(config()) == "busy"

    def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(game_files, "run_update", broken)
    assert files.update_game(config()) == "failed"
    monkeypatch.setattr(game_files, "game_folder", lambda config: None)
    assert files.update_game(config()) == "no_game"


def test_update_before_launch_is_optional_hourly_and_skips_a_running_game(monkeypatch):
    calls = []
    monkeypatch.setattr(files, "update_game", lambda config: calls.append(1) or "up_to_date")
    monkeypatch.setattr(content, "NETWORK_ENABLED", True)
    monkeypatch.setattr(files, "_last_check", None)
    from module.hna.sophon import repair
    monkeypatch.setattr(repair, "refuse_reason", lambda: "")

    assert files.update_before_launch(config(game_auto_update=False)) is None and not calls
    monkeypatch.setattr(files, "_last_check", None)
    assert files.update_before_launch(config()) == "up_to_date" and calls == [1]
    assert files.update_before_launch(config()) is None and calls == [1]  # Not again within the hour.

    monkeypatch.setattr(files, "_last_check", None)
    monkeypatch.setattr(repair, "refuse_reason", lambda: "game_running")
    assert files.update_before_launch(config()) is None and calls == [1]

    monkeypatch.setattr(files, "_last_check", None)
    monkeypatch.setattr(repair, "refuse_reason", lambda: "")

    def broken(config):
        raise RuntimeError("boom")

    monkeypatch.setattr(files, "update_game", broken)
    assert files.update_before_launch(config()) == "failed"


def test_predownload_game(monkeypatch, notes):
    monkeypatch.setattr(game_files, "check", lambda config: (status("0.75.0", "0.75.0"), "main", None))
    assert files.predownload_game(config()) == "none"
    monkeypatch.setattr(game_files, "check", lambda config: (status("0.75.0", "0.75.0", "0.76.0"), "main", "pre"))
    got = []
    monkeypatch.setattr(game_files, "run_predownload",
                        lambda folder, server, pre, installed, **kw: got.append((pre, installed)) or PredownloadResult())
    assert files.predownload_game(config()) == "done" and got == [("pre", "remote")]
    assert "0.76.0 已预下载完成" in notes[-1][0]


def test_time_limit_is_clamped():
    assert files.time_limit(config(update_game_timeout=0)) == 3600
    assert files.time_limit(config(update_game_timeout=99)) == 24 * 3600
    assert files.time_limit(config(update_game_timeout="x")) == 12 * 3600


def test_one_job_per_game_folder_at_a_time(tmp_path):
    lock = str(tmp_path / "game.lock")
    with game_files.files_lock("C:/Game", lock):
        with pytest.raises(game_files.Busy) as busy:
            with game_files.files_lock("C:/Game", lock):
                pass
        assert busy.value.args[0] == "files_busy"
    with game_files.files_lock("C:/Game", lock):
        pass  # Released after the first one finished.
