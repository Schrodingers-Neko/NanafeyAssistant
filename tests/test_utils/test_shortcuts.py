"""桌面快捷方式：内容计算、文件名清理，以及在临时文件夹里写出并读回 .lnk（不碰真实桌面）。"""
import sys
from pathlib import Path

import pytest

from utils import shortcuts

INSTALL = Path(r"C:\Games\NanafeyAssistant")
LAUNCHER = INSTALL / "Nanafey Launcher.exe"


def packaged(kind, **kwargs):
    return shortcuts.build(kind, frozen=True, executable=LAUNCHER, **kwargs)


def test_without_the_starter_the_shortcut_opens_the_launcher_itself():
    shortcut = packaged(shortcuts.LAUNCHER)
    assert shortcut.target == str(LAUNCHER)
    assert shortcut.arguments == ()
    assert shortcut.working_dir == str(INSTALL)
    assert shortcut.icon == str(LAUNCHER)
    assert shortcut.name == "Nanafey Assistant"


def test_game_shortcut_asks_the_launcher_to_start_the_game():
    shortcut = packaged(shortcuts.GAME)
    assert shortcut.arguments == ("--start-game",)
    assert shortcut.name == "Nanafey · 启动游戏"


def test_task_shortcut_runs_the_task_and_can_exit_afterwards():
    assert packaged(shortcuts.TASK, task="routine").arguments == ("routine",)
    shortcut = packaged(shortcuts.TASK, task="daily_checkin", exit_after=True)
    assert shortcut.arguments == ("daily_checkin", "-e")
    assert "米游社 / HoYoLAB 签到" in shortcut.description
    # 「/」不能出现在文件名里
    assert "/" not in shortcut.name


def test_a_custom_data_folder_is_carried_over():
    shortcut = packaged(shortcuts.TASK, task="main", data_dir=r"D:\Nanafey data")
    assert shortcut.arguments == ("main", "--data-dir", r"D:\Nanafey data")
    assert shortcut.command_line == r'main --data-dir "D:\Nanafey data"'


def test_install_dir_overrides_the_start_folder():
    assert packaged(shortcuts.LAUNCHER, install_dir=r"E:\Other").working_dir == r"E:\Other"


@pytest.mark.parametrize("task", ["game", "notify", "no_such_task"])
def test_tasks_that_cannot_be_shortcuts_are_refused(task):
    with pytest.raises(ValueError):
        packaged(shortcuts.TASK, task=task)


def test_unknown_kind_is_refused():
    with pytest.raises(ValueError):
        packaged("no_such_kind")


def test_shortcut_tasks_leave_out_game_and_notify():
    tasks = shortcuts.shortcut_tasks()
    assert "routine" in tasks and "main" in tasks
    assert "game" not in tasks and "notify" not in tasks
    assert shortcuts.shortcut_tasks({"routine": "日常", "notify": "测试消息推送"}) == {"routine": "日常"}


def test_packaged_shortcuts_go_through_the_starter(tmp_path):
    # Nanafey Shortcut.exe 在免 UAC 运行开启时不弹出 UAC；图标仍用启动器的
    launcher = tmp_path / "Nanafey Launcher.exe"
    starter = tmp_path / shortcuts.STARTER_EXE
    starter.write_bytes(b"")
    shortcut = shortcuts.build(shortcuts.GAME, frozen=True, executable=launcher)
    assert shortcut.target == str(starter)
    assert shortcut.arguments == ("--start-game",)
    assert shortcut.working_dir == str(tmp_path)
    assert shortcut.icon == str(launcher)


def test_source_checkout_uses_pythonw_and_shortcut_py(tmp_path):
    python = tmp_path / "python.exe"
    python.write_bytes(b"")
    (tmp_path / "pythonw.exe").write_bytes(b"")
    shortcut = shortcuts.build(shortcuts.GAME, frozen=False, executable=python, source_root=tmp_path)
    assert shortcut.target == str(tmp_path / "pythonw.exe")
    assert shortcut.arguments == (str(tmp_path / "shortcut.py"), "--start-game")
    assert shortcut.working_dir == str(tmp_path)
    assert shortcut.icon == str(tmp_path / "assets" / "logo" / "Nanafey.ico")


@pytest.mark.parametrize("raw, expected", [
    ("Nanafey · 日常", "Nanafey · 日常"),
    ('a<b>c:d"e/f\\g|h?i*j', "a b c d e f g h i j"),
    ("  trailing dots...  ", "trailing dots"),
    ("CON", "CON_"),
    ("com1.txt", "com1.txt_"),
    ("", "Nanafey Assistant"),
    ("...", "Nanafey Assistant"),
    ("x" * 200, "x" * shortcuts.MAX_NAME),
])
def test_safe_name(raw, expected):
    assert shortcuts.safe_name(raw) == expected


def test_a_custom_name_is_cleaned_and_kept():
    assert packaged(shortcuts.LAUNCHER, name=" 我的 / 小助手 ").name == "我的 小助手"
    assert packaged(shortcuts.LAUNCHER, name="   ").name == "Nanafey Assistant"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shortcuts")
def test_write_and_read_back_a_real_lnk(tmp_path):
    shortcut = packaged(shortcuts.TASK, task="routine", exit_after=True, data_dir=r"D:\Nanafey data")
    path = shortcuts.write(shortcut, tmp_path)
    assert path == tmp_path / "Nanafey · 日常.lnk"
    saved = shortcuts.read(path)
    assert saved == {
        "target": str(LAUNCHER),
        "arguments": r'routine -e --data-dir "D:\Nanafey data"',
        "working_dir": str(INSTALL),
        "icon": str(LAUNCHER),
        "description": "用 Nanafey 小助手运行「日常」",
    }


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shortcuts")
def test_an_existing_shortcut_is_only_replaced_when_asked(tmp_path):
    first = packaged(shortcuts.LAUNCHER)
    path = shortcuts.write(first, tmp_path)
    with pytest.raises(FileExistsError):
        shortcuts.write(packaged(shortcuts.LAUNCHER, install_dir=r"E:\Other"), tmp_path)
    assert shortcuts.read(path)["working_dir"] == str(INSTALL)
    shortcuts.write(packaged(shortcuts.LAUNCHER, install_dir=r"E:\Other"), tmp_path, replace=True)
    assert shortcuts.read(path)["working_dir"] == r"E:\Other"


def test_for_current_app_uses_the_working_folder_and_custom_data(monkeypatch, tmp_path):
    from utils import paths
    monkeypatch.setattr(paths, "layout", lambda: paths.Layout(tmp_path, tmp_path / "data", "custom"))
    shortcut = shortcuts.for_current_app(shortcuts.LAUNCHER)
    assert shortcut.working_dir == str(tmp_path)
    assert shortcut.arguments[-2:] == ("--data-dir", str(tmp_path / "data"))
    monkeypatch.setattr(paths, "layout", lambda: paths.Layout(tmp_path, tmp_path, "local"))
    assert "--data-dir" not in shortcuts.for_current_app(shortcuts.LAUNCHER).arguments


def test_desktop_dir_is_a_folder():
    assert shortcuts.desktop_dir().name


def test_workflow_shortcut_names_the_workflow_safely():
    shortcut = packaged(shortcuts.WORKFLOW, workflow="-早上 的流程", exit_after=True)
    # 写成 --workflow=名称：名称以「-」开头或带空格时，启动器也能原样收到
    assert shortcut.arguments == ("--workflow=-早上 的流程", "-e")
    assert shortcut.command_line == '"--workflow=-早上 的流程" -e'
    assert shortcut.name == "Nanafey · -早上 的流程"
    assert "流程「-早上 的流程」" in shortcut.description


@pytest.mark.parametrize("workflow", [None, "", "   "])
def test_workflow_shortcut_needs_a_workflow(workflow):
    with pytest.raises(ValueError):
        packaged(shortcuts.WORKFLOW, workflow=workflow)


def test_workflow_with_slashes_still_gives_a_valid_file_name():
    shortcut = packaged(shortcuts.WORKFLOW, workflow="A/B: C?")
    assert shortcut.arguments == ("--workflow=A/B: C?",)
    assert not set('/:?') & set(shortcut.name)


def test_start_menu_dir_is_the_programs_subfolder():
    folder = shortcuts.start_menu_dir()
    assert folder.name == "Nanafey Assistant" and folder.parent.name == "Programs"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows shortcuts")
def test_write_creates_a_missing_folder(tmp_path):
    folder = tmp_path / "Programs" / "Nanafey Assistant"
    path = shortcuts.write(packaged(shortcuts.LAUNCHER), folder)
    assert path.exists() and path.parent == folder
