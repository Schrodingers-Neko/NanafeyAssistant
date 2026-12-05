"""「运行流程」快捷方式（启动器的 --workflow）：参数检查、转给已打开的窗口、按名称运行流程，找不到时说明原因。"""
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[2]


def run_app(*args):
    return subprocess.run([sys.executable, str(ROOT / "app.py"), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=120)


def test_launcher_lists_workflow_in_its_help():
    result = run_app("--help")
    assert result.returncode == 0 and "--workflow" in result.stdout


@pytest.mark.parametrize("extra", [["routine"], ["--autostart"], ["--start-game"]])
def test_workflow_cannot_be_combined_with_other_starts(extra):
    result = run_app("--workflow=早上的流程", *extra)
    assert result.returncode == 2 and "--workflow" in result.stderr


def test_running_window_takes_the_workflow_request(monkeypatch):
    import app.main_window as module
    scheduled = []
    monkeypatch.setattr(module.QTimer, "singleShot", lambda ms, fn: scheduled.append(fn))
    window = SimpleNamespace(showNormal=Mock(), raise_=Mock(), activateWindow=Mock(), _executeStartupTask=Mock(),
                             startup_task="routine", startup_workflow=None, exit_on_complete=False)
    module.MainWindow.handle_external_activate(window, workflow="早上的流程", exit_on_complete=True)
    assert scheduled == [window._executeStartupTask]
    assert window.startup_workflow == "早上的流程" and window.startup_task is None and window.exit_on_complete
    # 之后再转来的是任务：不能还留着上一次的流程
    module.MainWindow.handle_external_activate(window, task="main")
    assert window.startup_task == "main" and window.startup_workflow is None


@pytest.fixture
def started(monkeypatch):
    import module.workflow as workflow
    import tasks.base.tasks as tasks
    commands = []
    monkeypatch.setattr(tasks, "start_task", commands.append)
    monkeypatch.setattr(workflow, "get_workflow_by_name", lambda name: {"name": name} if name == "早上的流程" else None)
    return commands


def test_startup_workflow_runs_by_name(started):
    import app.main_window as module
    window = SimpleNamespace(startup_workflow="早上的流程", startup_task=None)
    module.MainWindow._executeStartupTask(window)
    assert len(started) == 1
    command = started[0]
    assert command["program"] == "workflow" and command["workflow_name"] == "早上的流程"
    assert command["trigger"] == "startup"


def test_missing_workflow_says_so_and_runs_nothing(started, monkeypatch):
    import app.main_window as module
    warnings = []
    monkeypatch.setattr(module.InfoBar, "warning", lambda *args, **kwargs: warnings.append(args))
    window = SimpleNamespace(startup_workflow="改过名的流程", startup_task=None, exit_on_complete=True,
                             _show_main_window=Mock())
    module.MainWindow._executeStartupTask(window)
    assert started == []
    assert warnings and warnings[0][0] == "没有运行流程" and "改过名的流程" in warnings[0][1]
    # 没有运行任何东西，也就不会因为 -e 在之后别的运行结束时关闭小助手
    assert window.exit_on_complete is False and window.startup_workflow is None


def test_broken_workflow_files_do_not_crash_startup(started, monkeypatch):
    import app.main_window as module
    import module.workflow as workflow

    def broken(name):
        raise ValueError("流程文件损坏")
    monkeypatch.setattr(workflow, "get_workflow_by_name", broken)
    monkeypatch.setattr(module.InfoBar, "warning", lambda *args, **kwargs: None)
    window = SimpleNamespace(startup_workflow="早上的流程", startup_task=None, exit_on_complete=False,
                             _show_main_window=Mock())
    module.MainWindow._executeStartupTask(window)
    assert started == []


def test_startup_task_still_runs_as_before(started):
    import app.main_window as module
    window = SimpleNamespace(startup_workflow=None, startup_task="routine")
    module.MainWindow._executeStartupTask(window)
    assert started == [{"program": "self", "args": "routine", "trigger": "startup", "account": "all"}]
