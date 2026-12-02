import ast
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.mark.parametrize("failure", [RuntimeError("fail"), KeyboardInterrupt(), SystemExit(0)])
def test_main_finally_restores_before_outer_error_handling(failure):
    from module.config.platform import pin_game_connection

    tree = ast.parse(Path("main.py").read_text(encoding="utf-8"))
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in {"main", "_game_connection"}]
    action = Mock(side_effect=failure)
    events = Mock()
    restore, recover = events.restore, Mock()
    namespace = {"_run_action": action, "restore_temporary_graphics": restore,
                 "recover_temporary_graphics": recover, "log": Mock(), "task_power_request": events.power}
    namespace.update(cfg=SimpleNamespace(control_backend="local"), game=Mock(), HOST_TASKS=set(),
                     get_control_backend=lambda cfg: "local", task_is_supported=lambda action, cfg: True,
                     contextmanager=contextmanager, pin_game_connection=pin_game_connection,
                     run_session=SimpleNamespace(record={}))
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "main.py", "exec"), namespace)
    with pytest.raises(type(failure)):
        namespace["main"](action="daily")
    restore.assert_called_once_with(final=True)
    recover.assert_called_once()
    assert [call[0] for call in events.mock_calls] == ["restore", "power.release"]


def test_main_normal_return_restores():
    from module.config.platform import pin_game_connection

    tree = ast.parse(Path("main.py").read_text(encoding="utf-8"))
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in {"main", "_game_connection"}]
    restore = Mock()
    namespace = {"_run_action": Mock(return_value=True), "restore_temporary_graphics": restore,
                 "recover_temporary_graphics": Mock(), "log": Mock(), "task_power_request": Mock()}
    namespace.update(cfg=SimpleNamespace(control_backend="local"), game=Mock(), HOST_TASKS=set(),
                     get_control_backend=lambda cfg: "local", task_is_supported=lambda action, cfg: True,
                     contextmanager=contextmanager, pin_game_connection=pin_game_connection,
                     run_session=SimpleNamespace(record={}))
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "main.py", "exec"), namespace)
    assert namespace["main"](action="daily") is True
    restore.assert_called_once_with(final=True)


def test_force_stop_restores_before_os_exit():
    tree = ast.parse(Path("main.py").read_text(encoding="utf-8"))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_force_stop")
    calls = Mock()
    exit_mock = Mock(side_effect=SystemExit(6))
    calls.attach_mock(exit_mock, "exit")
    namespace = {"restore_temporary_graphics": calls.restore, "run_session": calls.session,
                 "os": SimpleNamespace(_exit=exit_mock), "log": Mock(),
                 "STOP_GRACE_SECONDS": 5, "STATUS_STOPPED": "stopped", "EXIT_STOPPED": 6}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "main.py", "exec"), namespace)
    with pytest.raises(SystemExit):
        namespace["_force_stop"]()
    names = [call[0] for call in calls.mock_calls]
    assert names.index("restore") < names.index("session.finish") < names.index("exit")


@pytest.mark.parametrize("backend", ["local"])
def test_stop_releases_game_resources_before_success_pause(monkeypatch, backend):
    import tasks.game as game
    events = Mock()
    monkeypatch.setattr(game, "cfg", SimpleNamespace(after_finish="None", play_audio=False, control_backend=backend))
    monkeypatch.setattr(game, "get_game_controller", Mock(return_value=events.controller))
    monkeypatch.setattr(game, "ocr", Mock())
    monkeypatch.setattr(game, "restore_temporary_graphics", events.restore)
    monkeypatch.setattr(game, "pause_on_success", events.pause)
    monkeypatch.setattr(game, "task_power_request", events.power)
    with pytest.raises(SystemExit):
        game.stop()
    assert [call[0] for call in events.mock_calls] == ["restore", "power.release", "pause"]
    events.restore.assert_called_once_with(final=True)


def test_stop_releases_power_before_after_finish_sleep(monkeypatch):
    import module.game.base as base
    import tasks.game as game

    events = Mock()
    controller = base.GameControllerBase()
    controller.stop_game = events.stop_game
    monkeypatch.setattr(game, "cfg", SimpleNamespace(after_finish="Sleep", play_audio=False, control_backend="local"))
    monkeypatch.setattr(game, "get_game_controller", Mock(return_value=controller))
    monkeypatch.setattr(game, "ocr", Mock())
    monkeypatch.setattr(game, "restore_temporary_graphics", events.restore)
    monkeypatch.setattr(game, "task_power_request", events.power)
    monkeypatch.setattr(base, "time", SimpleNamespace(sleep=events.delay))
    monkeypatch.setattr(base, "os", SimpleNamespace(system=events.system))

    with pytest.raises(SystemExit):
        game.stop()
    assert [call[0] for call in events.mock_calls][:5] == [
        "stop_game", "restore", "power.release", "delay", "system",
    ]


def test_start_requests_power_before_preparing_any_backend(monkeypatch):
    import tasks.game as game

    events = Mock()
    monkeypatch.setattr(game, "task_power_request", events.power)
    monkeypatch.setattr(game, "start_game", events.start_game)

    game.start()

    assert [call[0] for call in events.mock_calls] == ["power.acquire", "start_game"]


def test_stop_game_restores_after_process_termination(monkeypatch):
    import module.game.local as local
    events = Mock()
    controller = object.__new__(local.LocalGameController)
    controller.process_name = "StarRail"
    controller.logger = Mock()
    controller.terminate_named_process = events.terminate
    monkeypatch.setattr(local, "restore_temporary_graphics", events.restore)
    assert controller.stop_game()
    assert [call[0] for call in events.mock_calls] == ["terminate", "restore"]
