"""定时循环回归：使用真实等待/完成函数，隔离游戏、时钟和运行锁。"""
import ast
from contextlib import contextmanager, nullcontext
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from tasks.base.task_steps import GameRecoveryError


class EndRun(BaseException):
    pass


@pytest.fixture
def loop(monkeypatch):
    import tasks.game as game
    from utils.date import Date

    cfg = MagicMock()
    cfg.control_backend = None
    cfg.ui_profile = None
    cfg.cloud_game_enable = False
    cfg.after_finish = "Loop"
    cfg.play_audio = False
    cfg.notify_merge = False
    cfg.scheduled_time = "4:00"
    cfg.notify_template = {"ContinueTime": "下次运行 {time}", "ErrorOccurred": "错误 {error}"}
    clock = SimpleNamespace(now=0, sleeps=[])

    def sleep(seconds):
        clock.sleeps.append(seconds)
        clock.now += seconds

    events = []

    @contextmanager
    def idle(**kwargs):
        events.append("release")
        yield
        events.append("reacquire")

    cfg._load_config.side_effect = lambda: events.append("reload")
    monkeypatch.setattr(game, "cfg", cfg)
    monkeypatch.setattr(game, "time", SimpleNamespace(time=lambda: clock.now, sleep=sleep))
    monkeypatch.setattr(game, "idle_without_run_lock", idle)
    monkeypatch.setattr(game, "is_gui_started", lambda: False)
    monkeypatch.setattr(game, "get_game_controller", MagicMock())
    monkeypatch.setattr(game, "ocr", MagicMock())
    monkeypatch.setattr(game, "notif", MagicMock())
    monkeypatch.setattr(game, "log", MagicMock())
    monkeypatch.setattr(game, "task_power_request", SimpleNamespace(release=lambda log: events.append("release_power")))

    class FrozenDatetime(datetime):
        @classmethod
        def now(cls):
            return cls(2026, 11, 5, 3, 58)

    monkeypatch.setattr("utils.date.datetime", FrozenDatetime)
    monkeypatch.setattr(game, "Date", Date)
    return SimpleNamespace(game=game, cfg=cfg, clock=clock, events=events)


def test_wait_releases_lock_reloads_and_never_reads_power(loop):
    loop.game.after_finish_is_loop()
    assert loop.clock.sleeps == [60, 60]
    assert loop.events == ["release_power", "release", "reacquire", "reload"]
    loop.game.get_game_controller().stop_game.assert_called_once_with()
    loop.game.ocr.exit_ocr.assert_called_once_with()
    loop.game.notif.flush_batch.assert_called_once()


def test_sleep_resume_uses_wall_clock(loop):
    def resume(seconds):
        loop.clock.sleeps.append(seconds)
        loop.clock.now += 86400
    loop.game.time.sleep = resume
    loop.game.after_finish_is_loop()
    assert loop.clock.sleeps == [60]
    assert loop.events[-1] == "reload"


def test_preserved_local_game_wait_releases_resources_and_honors_stop(loop, monkeypatch):
    from utils.pause import RunStopRequested

    def check_stop():
        if loop.clock.now:
            raise RunStopRequested

    monkeypatch.setattr(loop.game, "pause_ctl", SimpleNamespace(enabled=True, check_stop=check_stop))

    with pytest.raises(RunStopRequested):
        loop.game.after_finish_is_loop(preserve_game=True)

    assert loop.clock.sleeps == [1]
    assert loop.events == ["release_power", "release"]
    loop.game.get_game_controller.assert_not_called()
    loop.game.ocr.exit_ocr.assert_called_once_with()


@pytest.mark.parametrize("trigger", ["startup", "finished", "failed"])
def test_main_loop_waits_then_starts_next_run(loop, trigger):
    game = loop.game
    from module.config.platform import get_control_backend
    real_stop = game.stop
    starts = []
    if trigger == "failed":
        loop.cfg.cloud_game_enable = True

    def start():
        starts.append(loop.clock.now)
        if trigger == "startup" or len(starts) == 2:
            raise EndRun

    # 与现有启动等待测试一致，仅加载主循环，避免 CLI 入口初始化副作用。
    source = Path(__file__).resolve().parents[2] / "main.py"
    tree = ast.parse(source.read_text(encoding="utf-8-sig"))
    run = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run_main_actions")
    scope = dict(game=SimpleNamespace(start=start, stop=real_stop,
                                     after_finish_is_loop=game.after_finish_is_loop),
                 cfg=loop.cfg, version=MagicMock(), run_routine=MagicMock(), reward=MagicMock(),
                 notif=game.notif, telemetry=MagicMock(), time=game.time,
                 GameRecoveryError=GameRecoveryError,
                 get_ui_profile=lambda cfg: SimpleNamespace(name="pc_1080"), get_control_backend=get_control_backend,
                 is_gui_started=game.is_gui_started, _game_connection=lambda _: nullcontext())
    scope["run_routine"].return_value = trigger != "failed"
    exec(compile(ast.Module(body=[run], type_ignores=[]), str(source), "exec"), scope)
    with pytest.raises(EndRun):
        scope["run_main_actions"](no_run_immediately=trigger == "startup")
    assert starts == ([120] if trigger == "startup" else [0, 120])
    assert loop.events == ["release_power", "release", "reacquire", "reload"]
    if trigger == "finished":
        scope["run_routine"].assert_called_once_with(full_run=True)
        scope["reward"].start.assert_not_called()
    if trigger == "failed":
        scope["telemetry"].track_task_complete.assert_called_once_with("main", False, 0)
        game.get_game_controller.return_value.stop_game.assert_called_once_with()
