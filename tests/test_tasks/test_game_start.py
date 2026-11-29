"""The Nexus Anima start flow: launch, wait for the window, make it usable."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import tasks.game as game


@pytest.fixture
def start(monkeypatch):
    controller = SimpleNamespace(start_game_process=Mock(return_value=True), is_game_running=Mock(return_value=True),
                                 launched_new_process=True, process_name="NexusAnima",
                                 recover_failed_unlocker=Mock(), report_unlocker_status=Mock(return_value=None))
    monkeypatch.setattr(game, "get_game_controller", lambda *_: controller)
    monkeypatch.setattr(game, "cfg", SimpleNamespace(start_game_timeout=1))
    monkeypatch.setattr(game, "pause_ctl", SimpleNamespace(checkpoint=lambda: None))
    monkeypatch.setattr(game, "wait_until", lambda condition, timeout, period=1: condition())
    window = Mock()
    monkeypatch.setattr(game, "_wait_for_local_window", window)
    return SimpleNamespace(controller=controller, window=window)


def test_launches_then_waits_for_a_usable_window(start):
    game.start_game()
    start.controller.start_game_process.assert_called_once_with()
    start.window.assert_called_once()
    assert start.window.call_args.args[0] is start.controller
    # Once the window is up, what HNAUnlocker applied is reported, within a bounded wait.
    assert start.controller.report_unlocker_status.call_args.args[0] <= game.UNLOCKER_REPORT_SECONDS


def test_waiting_for_the_window_checks_for_a_failed_unlocker(start, monkeypatch):
    start.controller.is_game_running.side_effect = [False, True]
    monkeypatch.setattr(game, "wait_until", lambda condition, timeout, period=1: condition() or condition())
    game.start_game()
    start.controller.recover_failed_unlocker.assert_called_once()


def test_failed_launch_raises_without_waiting(start):
    start.controller.start_game_process.return_value = False
    with pytest.raises(RuntimeError):
        game.start_game()
    start.window.assert_not_called()


def test_missing_window_keeps_the_game_and_reports_unavailable(start):
    start.controller.is_game_running.return_value = False
    with pytest.raises(game.GameStartupUnavailable):
        game.start_game()
    start.window.assert_not_called()


def test_reused_process_that_exited_is_reported(start, monkeypatch):
    start.controller.is_game_running.return_value = False
    start.controller.launched_new_process = False
    monkeypatch.setattr(game, "_local_game_process_running", lambda _: False)
    with pytest.raises(game.GameWindowLost):
        game.start_game()


def test_task_readiness_callback_must_confirm(start):
    with pytest.raises(game.GameStartupUnavailable):
        game.start_game(screen_ready=lambda: False)
    game.start_game(screen_ready=lambda: True)
