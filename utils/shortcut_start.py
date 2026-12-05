# coding:utf-8
"""快捷方式的启动程序 Nanafey Shortcut.exe（源码运行时为 pythonw shortcut.py）：不需要管理员权限，没有窗口。

桌面和开始菜单的快捷方式都指向它（见 utils/shortcuts.py），参数原样转给启动器：
- 开启了「免 UAC 运行」（两个计划任务都对本安装生效，见 utils/uac_free.py）时，启动打开图形界面的计划任务，
  启动器直接以管理员权限运行，不弹出 UAC；
- 否则，或启动计划任务失败时，照旧打开 Nanafey Launcher.exe，由 Windows 询问管理员权限。
小助手已经打开时，新启动的启动器会把请求转给已打开的窗口后退出，这里不用另外处理。
"""
import os
import sys
from subprocess import list2cmdline

LAUNCHER_EXE = "Nanafey Launcher.exe"
STARTER_EXE = "Nanafey Shortcut.exe"
ASFW_ANY = -1
SW_SHOWNORMAL = 1


def launcher_command() -> tuple:
    """启动器的程序路径和固定参数（工作目录已是安装目录）。"""
    if getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(os.path.abspath(sys.executable)), LAUNCHER_EXE), []
    return sys.executable, [os.path.abspath("app.py")]


def _allow_foreground():
    """让计划任务启动的启动器可以把窗口放到最前面（本程序由用户点击启动，有这个权利）。"""
    try:
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(ASFW_ANY)
    except Exception:
        pass


def start_by_task(args) -> bool:
    """免 UAC 运行可用时通过计划任务打开启动器；返回是否已启动。"""
    try:
        from utils import uac_free
        if not uac_free.shortcuts_skip_uac():
            return False
        from utils.schedule import run_task
        _allow_foreground()
        run_task(uac_free.LAUNCHER_TASK_NAME, list2cmdline(list(args)))
        return True
    except Exception:
        return False


def start_with_uac(args) -> bool:
    """直接打开启动器（它需要管理员权限，由 Windows 询问）；返回是否已启动（在 UAC 里选「否」也算没有启动）。"""
    import ctypes
    program, fixed = launcher_command()
    result = ctypes.windll.shell32.ShellExecuteW(None, "open", program, list2cmdline(fixed + list(args)),
                                                os.getcwd(), SW_SHOWNORMAL)
    return result > 32


def main(args) -> int:
    if start_by_task(args):
        return 0
    try:
        return 0 if start_with_uac(args) else 1
    except Exception:
        return 1
