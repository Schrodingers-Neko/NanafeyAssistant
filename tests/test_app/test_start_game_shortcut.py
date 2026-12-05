"""「启动游戏」快捷方式（启动器的 --start-game）：参数、转给已打开的窗口、等游戏文件检查后像主页按钮一样启动。"""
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


def test_launcher_lists_start_game_in_its_help():
    result = run_app("--help")
    assert result.returncode == 0 and "--start-game" in result.stdout


@pytest.mark.parametrize("extra", [["routine"], ["--autostart"]])
def test_start_game_cannot_be_combined_with_a_task_or_autostart(extra):
    result = run_app("--start-game", *extra)
    assert result.returncode == 2 and "--start-game" in result.stderr


def test_running_window_takes_the_start_game_request(monkeypatch):
    import app.main_window as module
    scheduled = []
    monkeypatch.setattr(module.QTimer, "singleShot", lambda ms, fn: scheduled.append(fn))
    window = SimpleNamespace(showNormal=Mock(), raise_=Mock(), activateWindow=Mock(), startGameFromShortcut=Mock())
    module.MainWindow.handle_external_activate(window, start_game=True)
    assert scheduled == [window.startGameFromShortcut]
    scheduled.clear()
    module.MainWindow.handle_external_activate(window)
    assert scheduled == []


class Files:
    def __init__(self, kind="", status=None, folder="C:/Game"):
        self.kind, self.status, self._folder = kind, status, folder

    def folder(self):
        return self._folder


def fake_window(files, twin=False):
    import app.main_window as module
    home = SimpleNamespace(startFromShortcut=Mock())
    window = SimpleNamespace(
        _show_main_window=Mock(), _desktop_twin_hosting=twin, launcherInterface=home, gameFiles=files,
        switchTo=Mock(), SHORTCUT_FILES_WAIT_MS=module.MainWindow.SHORTCUT_FILES_WAIT_MS,
        SHORTCUT_FIRST_CHECK_MS=module.MainWindow.SHORTCUT_FIRST_CHECK_MS,
    )
    window.startGameFromShortcut = lambda waited=0: module.MainWindow.startGameFromShortcut(window, waited)
    return window, home


@pytest.fixture
def timers(monkeypatch):
    import app.main_window as module
    scheduled = []
    monkeypatch.setattr(module.QTimer, "singleShot", lambda ms, fn: scheduled.append(fn))
    return scheduled


def start(window, waited=0):
    import app.main_window as module
    module.MainWindow.startGameFromShortcut(window, waited)


def test_waits_while_the_game_files_are_being_checked(timers):
    window, home = fake_window(Files(kind="check"))
    start(window)
    window._show_main_window.assert_called_once()
    window.switchTo.assert_called_once_with(home)
    home.startFromShortcut.assert_not_called()
    assert len(timers) == 1
    window.gameFiles.kind, window.gameFiles.status = "", SimpleNamespace()  # The check finished.
    timers.pop()()
    home.startFromShortcut.assert_called_once()


def test_waits_for_the_first_check_but_not_for_ever_when_offline(timers):
    window, home = fake_window(Files())  # No result yet and no check running (it starts 3 s after launch).
    start(window)
    assert timers and not home.startFromShortcut.called
    start(window, waited=window.SHORTCUT_FIRST_CHECK_MS)  # Offline: no check ever comes.
    home.startFromShortcut.assert_called_once()


def test_gives_up_waiting_after_the_limit(timers):
    window, home = fake_window(Files(kind="check"))
    start(window, waited=window.SHORTCUT_FILES_WAIT_MS)
    home.startFromShortcut.assert_called_once()


def test_no_game_folder_means_no_waiting(timers):
    window, home = fake_window(Files(folder=None))
    start(window)
    home.startFromShortcut.assert_called_once()
    assert timers == []


def test_desktop_twin_says_why_and_does_not_start(timers, monkeypatch):
    import app.main_window as module
    warnings = []
    monkeypatch.setattr(module.InfoBar, "warning", lambda *args, **kwargs: warnings.append(args))
    window, home = fake_window(Files(), twin=True)
    start(window)
    home.startFromShortcut.assert_not_called()
    assert warnings and warnings[0][0] == "桌面分身运行中"


# Home ----------------------------------------------------------------------------------------------

@pytest.fixture
def home_page(qtbot, tmp_path, monkeypatch):
    from qfluentwidgets import InfoBar
    from PySide6.QtWidgets import QWidget
    from module.hna import content, game_files, unlocker
    from app.home import background as bg
    monkeypatch.setattr(content, "cache_dir", lambda: str(tmp_path))
    monkeypatch.setattr(bg, "_instance", None)
    monkeypatch.setattr(unlocker, "resolve_path", lambda config: None)
    game = tmp_path / "game"
    game.mkdir()
    monkeypatch.setattr(game_files, "game_folder", lambda config: str(game))
    notices = []
    monkeypatch.setattr(InfoBar, "warning", lambda title, content, **kw: notices.append(("warning", title, content)))
    monkeypatch.setattr(InfoBar, "info", lambda title, content, **kw: notices.append(("info", title, content)))

    def build():
        window = QWidget()
        window.startGame = Mock()
        qtbot.addWidget(window)
        from app.home_interface import HomeInterface
        page = HomeInterface(window)
        return window, page, notices
    return build


def test_shortcut_starts_the_game_like_the_big_button(home_page):
    window, page, notices = home_page()
    page.startFromShortcut()
    window.startGame.assert_called_once()
    assert notices == []


@pytest.mark.parametrize("mode, text", [
    ("install", "还没有安装游戏，请先在主页安装游戏"),
    ("update", "游戏需要更新，请先在主页更新游戏"),
    ("pause", "正在下载游戏文件，完成后再启动游戏"),
])
def test_shortcut_does_not_install_or_update_the_game(home_page, monkeypatch, mode, text):
    window, page, notices = home_page()
    monkeypatch.setattr(page.launchPanel, "showFiles", lambda *args: setattr(page.launchPanel, "mode", mode))
    page.startFromShortcut()
    window.startGame.assert_not_called()
    assert notices == [("warning", "没有启动游戏", text)]


@pytest.mark.parametrize("mode", ["launching", "end", "ending"])
def test_shortcut_while_the_game_runs_only_says_so(home_page, monkeypatch, mode):
    window, page, notices = home_page()
    monkeypatch.setattr(page.launchPanel, "showFiles", lambda *args: setattr(page.launchPanel, "mode", mode))
    page.startFromShortcut()
    window.startGame.assert_not_called()
    assert notices == [("info", "游戏已在运行", "无需重复启动游戏")]


def test_disabled_start_button_lets_start_game_explain(home_page, monkeypatch):
    window, page, notices = home_page()

    def busy(*args):
        page.launchPanel.mode = "start"
        page.launchPanel.startButton.setEnabled(False)
    monkeypatch.setattr(page.launchPanel, "showFiles", busy)
    page.startFromShortcut()
    window.startGame.assert_called_once()  # startGame shows why it can't start.
