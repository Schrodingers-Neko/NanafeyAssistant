"""快捷方式的启动程序（Nanafey Shortcut.exe / shortcut.py）：免 UAC 运行开启时走计划任务，否则照旧打开启动器。

计划任务和 ShellExecute 都被替换，测试从不启动真实的启动器。
"""
import os
import sys

import pytest

import utils.schedule as schedule
from utils import shortcut_start, uac_free


@pytest.fixture
def calls(monkeypatch):
    record = {"task": [], "shell": []}
    monkeypatch.setattr(uac_free, "shortcuts_skip_uac", lambda: record.get("skip", False))
    monkeypatch.setattr(schedule, "run_task", lambda name, params: record["task"].append((name, params)))
    monkeypatch.setattr(shortcut_start, "_allow_foreground", lambda: None)

    def shell(args):
        record["shell"].append(list(args))
        return record.get("shell_ok", True)
    monkeypatch.setattr(shortcut_start, "start_with_uac", shell)
    return record


def test_uac_free_goes_through_the_launcher_task(calls):
    calls["skip"] = True
    assert shortcut_start.main(["--workflow=早上的 流程", "-e"]) == 0
    assert calls["task"] == [(uac_free.LAUNCHER_TASK_NAME, '"--workflow=早上的 流程" -e')]
    assert calls["shell"] == []


def test_no_arguments_open_the_assistant(calls):
    calls["skip"] = True
    assert shortcut_start.main([]) == 0
    assert calls["task"] == [(uac_free.LAUNCHER_TASK_NAME, "")]


def test_without_uac_free_the_launcher_opens_and_windows_asks(calls):
    assert shortcut_start.main(["--start-game"]) == 0
    assert calls["task"] == [] and calls["shell"] == [["--start-game"]]


def test_a_task_that_fails_to_start_falls_back_to_the_prompt(calls, monkeypatch):
    calls["skip"] = True

    def broken(name, params):
        raise OSError("任务被禁用")
    monkeypatch.setattr(schedule, "run_task", broken)
    assert shortcut_start.main(["routine"]) == 0
    assert calls["shell"] == [["routine"]]


def test_unreadable_tasks_fall_back_to_the_prompt(calls, monkeypatch):
    def broken():
        raise OSError("任务计划服务不可用")
    monkeypatch.setattr(uac_free, "shortcuts_skip_uac", broken)
    assert shortcut_start.main(["routine"]) == 0
    assert calls["shell"] == [["routine"]]


def test_declining_the_prompt_is_a_failed_start(calls):
    calls["shell_ok"] = False
    assert shortcut_start.main(["routine"]) == 1


def test_launcher_command(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "Nanafey Shortcut.exe"))
    assert shortcut_start.launcher_command() == (str(tmp_path / "Nanafey Launcher.exe"), [])
    monkeypatch.setattr(sys, "frozen", False)
    monkeypatch.chdir(tmp_path)
    assert shortcut_start.launcher_command() == (sys.executable, [os.path.abspath("app.py")])


@pytest.mark.skipif(sys.platform != "win32", reason="ShellExecute")
def test_start_with_uac_passes_the_arguments(monkeypatch, tmp_path):
    import ctypes
    seen = []

    class Shell:
        @staticmethod
        def ShellExecuteW(hwnd, verb, program, params, folder, show):
            seen.append((verb, program, params, folder, show))
            return 42

    class Windll:
        shell32 = Shell

    monkeypatch.setattr(ctypes, "windll", Windll)
    monkeypatch.setattr(shortcut_start, "launcher_command", lambda: ("C:/x/Nanafey Launcher.exe", []))
    monkeypatch.chdir(tmp_path)
    assert shortcut_start.start_with_uac(["--workflow=a b", "-e"]) is True
    assert seen == [("open", "C:/x/Nanafey Launcher.exe", '"--workflow=a b" -e', str(tmp_path), 1)]
