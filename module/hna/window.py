"""Find the Nexus Anima window by its process when the configured title doesn't match.

The client's window title isn't confirmed yet (the Unity product name is "ABC"), so the configured
`game_title_name` may be wrong. Once the game runs, its real title is read from the window owned by
NexusAnima.exe and saved, so title-based screenshots and window lookups keep working.
"""
import os
import sys

from . import GAME_EXE, WINDOW_CLASS


def find_window(process_name=GAME_EXE):
    """(hwnd, title) of the visible game window owned by the process, or (0, "")."""
    if sys.platform != "win32":
        return 0, ""
    import psutil
    import win32gui
    import win32process

    wanted = process_name.lower()
    if not wanted.endswith(".exe"):
        wanted += ".exe"
    found = []

    def visit(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd) or win32gui.GetClassName(hwnd) != WINDOW_CLASS:
            return True
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if os.path.basename(psutil.Process(pid).exe()).lower() == wanted:
                found.append((hwnd, win32gui.GetWindowText(hwnd)))
                return False
        except (psutil.Error, OSError):
            pass
        return True

    try:
        win32gui.EnumWindows(visit, None)
    except Exception:
        # Stopping the enumeration early makes EnumWindows report failure with whatever the last
        # error happened to be, so the error itself carries no meaning: rely on what was found.
        pass
    return found[0] if found else (0, "")


def sync_title(config, logger=None):
    """Save the running game's real window title if it differs from game_title_name. Returns the title."""
    _, title = find_window(config.get_value("game_process_name") or GAME_EXE)
    if title and title != config.get_value("game_title_name"):
        config.set_value("game_title_name", title)
        if logger is not None:
            logger.info(f"已更新游戏窗口标题：{title}")
    return title
