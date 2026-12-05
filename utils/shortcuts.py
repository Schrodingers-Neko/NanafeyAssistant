# coding:utf-8
"""桌面与开始菜单快捷方式：打开小助手、启动游戏、运行某个任务或流程（设置 → 高级 → 启动与权限）。

快捷方式都指向没有窗口的 Nanafey Shortcut.exe（从源码运行时是 pythonw 加 shortcut.py，见 utils/shortcut_start.py），
它把参数原样转给启动器 Nanafey Launcher.exe：
- 打开小助手：不带参数；
- 启动游戏：--start-game，与主页「开始游戏」相同；
- 运行任务：任务名，可加 -e 在任务完成后关闭小助手；
- 运行流程：--workflow=流程名，同样可加 -e。
小助手已经打开时，新启动的启动器把请求转给已打开的窗口后退出。启动器需要管理员权限：
开启了「免 UAC 运行」时通过计划任务启动，不再询问；否则每次打开快捷方式 Windows 都会询问一次。
开关免 UAC 运行不用重新创建快捷方式。

build() 只计算快捷方式的内容（纯数据，便于测试）；write() 用 pywin32 的 IShellLink 写出 .lnk 文件。
"""
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from module.localization import tr
from utils.tasks import AVAILABLE_TASKS

LAUNCHER = "launcher"
GAME = "game"
TASK = "task"
WORKFLOW = "workflow"
KINDS = (LAUNCHER, GAME, TASK, WORKFLOW)
# 不放进快捷方式的任务：启动游戏另有专门的快捷方式，测试消息推送只用于检查设置。
EXCLUDED_TASKS = frozenset({"game", "notify"})
START_GAME_ARG = "--start-game"
WORKFLOW_ARG = "--workflow"
START_MENU_FOLDER = "Nanafey Assistant"
STARTER_EXE = "Nanafey Shortcut.exe"
EXIT_ARG = "-e"
MAX_NAME = 80
_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$", re.IGNORECASE)


@dataclass(frozen=True)
class Shortcut:
    name: str  # 文件名（不含 .lnk）
    target: str
    arguments: tuple[str, ...]
    working_dir: str
    icon: str
    description: str

    @property
    def command_line(self) -> str:
        return subprocess.list2cmdline(self.arguments)


def shortcut_tasks(tasks=None) -> dict[str, str]:
    """可以做成快捷方式的任务：task_id → 名称（msgid）。tasks 默认是全部任务，可传入当前后端支持的任务。"""
    tasks = AVAILABLE_TASKS if tasks is None else tasks
    return {task_id: name for task_id, name in tasks.items() if task_id not in EXCLUDED_TASKS}


def default_name(kind, task=None, workflow=None) -> str:
    if kind == LAUNCHER:
        return "Nanafey Assistant"
    if kind == GAME:
        return "Nanafey · " + tr("启动游戏")
    if kind == WORKFLOW:
        return "Nanafey · " + workflow
    return "Nanafey · " + tr(AVAILABLE_TASKS[task])


def description(kind, task=None, workflow=None) -> str:
    if kind == LAUNCHER:
        return tr("打开 Nanafey 小助手")
    if kind == GAME:
        return tr("用 Nanafey 小助手启动游戏")
    if kind == WORKFLOW:
        return tr("用 Nanafey 小助手运行流程「{workflow}」").format(workflow=workflow)
    return tr("用 Nanafey 小助手运行「{task}」").format(task=tr(AVAILABLE_TASKS[task]))


def safe_name(name, fallback="Nanafey Assistant") -> str:
    """把名称变成 Windows 允许的文件名：去掉非法字符、首尾空格和句点，避开设备名，限制长度。"""
    text = _INVALID.sub(" ", str(name or ""))
    text = re.sub(r"\s+", " ", text).strip(" .")[:MAX_NAME].strip(" .")
    if not text:
        text = fallback
    if _RESERVED.match(text):
        text = f"{text}_"
    return text


SOURCE_ROOT = Path(__file__).resolve().parents[1]


def target_command(frozen, executable, source_root) -> tuple[str, tuple[str, ...]]:
    """快捷方式的程序路径和固定参数：打包版是启动器旁边的 Nanafey Shortcut.exe（找不到时直接用启动器），
    源码版是 pythonw 加 shortcut.py。executable 是启动器（打包版）或 Python（源码版）。"""
    executable = Path(executable)
    if frozen:
        starter = executable.with_name(STARTER_EXE)
        return str(starter if starter.is_file() else executable), ()
    # 源码版用 pythonw.exe，避免多出一个命令行窗口
    windowed = executable.with_name("pythonw.exe")
    return str(windowed if windowed.is_file() else executable), (str(Path(source_root) / "shortcut.py"),)


def build(kind, *, task=None, workflow=None, exit_after=False, name=None, install_dir=None, data_dir=None,
          frozen=None, executable=None, source_root=None) -> Shortcut:
    """快捷方式的全部内容。

    install_dir：快捷方式的起始位置（小助手按工作目录找自己的文件），默认是启动器所在的文件夹；
    data_dir：本次使用 --data-dir 指定的数据文件夹，快捷方式沿用它。
    """
    if kind not in KINDS:
        raise ValueError(f"未知的快捷方式类型：{kind}")
    if kind == TASK and task not in shortcut_tasks():
        raise ValueError(f"这个任务不能做成快捷方式：{task}")
    workflow = str(workflow or "").strip() if kind == WORKFLOW else None
    if kind == WORKFLOW and not workflow:
        raise ValueError("没有选择流程")
    task = task if kind == TASK else None
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    source_root = Path(source_root or SOURCE_ROOT)
    target, arguments = target_command(frozen, executable or sys.executable, source_root)
    arguments = list(arguments)
    if kind == GAME:
        arguments.append(START_GAME_ARG)
    elif kind in (TASK, WORKFLOW):
        # 流程名写成 --workflow=名称，名称以「-」开头时也不会被当成选项
        arguments.append(task if kind == TASK else f"{WORKFLOW_ARG}={workflow}")
        if exit_after:
            arguments.append(EXIT_ARG)
    if data_dir:
        arguments += ["--data-dir", str(data_dir)]
    working_dir = Path(install_dir) if install_dir else (Path(target).parent if frozen else source_root)
    # 打包版用启动器自己的图标（跟随以后的图标更新）；源码版的 Python 没有小助手图标，改用 ICO 文件。
    icon = str(executable or sys.executable) if frozen else str(working_dir / "assets" / "logo" / "Nanafey.ico")
    fallback = default_name(kind, task, workflow)
    return Shortcut(
        name=safe_name(name or fallback, safe_name(fallback)),
        target=target,
        arguments=tuple(arguments),
        working_dir=str(working_dir),
        icon=icon,
        description=description(kind, task, workflow),
    )


def for_current_app(kind, *, task=None, workflow=None, exit_after=False, name=None) -> Shortcut:
    """当前这份小助手的快捷方式：安装目录取工作目录，使用 --data-dir 时一并带上。"""
    from utils import paths
    current = paths.layout()
    data_dir = current.root if current.mode == "custom" else None
    return build(kind, task=task, workflow=workflow, exit_after=exit_after, name=name, install_dir=current.install,
                 data_dir=data_dir)


def desktop_dir() -> Path:
    """当前用户的桌面文件夹（桌面被移到 OneDrive 等位置时也能找到）。"""
    if sys.platform == "win32":
        try:
            from win32com.shell import shell
            return Path(shell.SHGetKnownFolderPath(shell.FOLDERID_Desktop))
        except Exception:
            pass
    return Path(os.path.expanduser("~")) / "Desktop"


def start_menu_dir() -> Path:
    """当前用户开始菜单「程序」下的 Nanafey Assistant 文件夹（不存在时由 write() 创建）。"""
    folder = None
    if sys.platform == "win32":
        try:
            from win32com.shell import shell
            folder = Path(shell.SHGetKnownFolderPath(shell.FOLDERID_Programs))
        except Exception:
            folder = None
    if folder is None:
        folder = Path(os.environ.get("APPDATA") or os.path.expanduser("~")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    return folder / START_MENU_FOLDER


def path_in(folder, shortcut: Shortcut) -> Path:
    return Path(folder) / f"{shortcut.name}.lnk"


def write(shortcut: Shortcut, folder=None, replace=False) -> Path:
    """写出 .lnk 文件并返回路径；同名文件已存在且 replace 为 False 时抛出 FileExistsError。"""
    import pythoncom
    from win32com.shell import shell

    folder = Path(folder) if folder else desktop_dir()
    path = path_in(folder, shortcut)
    if path.exists() and not replace:
        raise FileExistsError(path)
    folder.mkdir(parents=True, exist_ok=True)
    link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                      shell.IID_IShellLink)
    link.SetPath(shortcut.target)
    link.SetArguments(shortcut.command_line)
    link.SetWorkingDirectory(shortcut.working_dir)
    link.SetIconLocation(shortcut.icon, 0)
    link.SetDescription(shortcut.description)
    link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(path), 0)
    return path


def read(path) -> dict:
    """读回 .lnk 文件的内容（测试和排查用）。"""
    import pythoncom
    from win32com.shell import shell

    link = pythoncom.CoCreateInstance(shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
                                      shell.IID_IShellLink)
    link.QueryInterface(pythoncom.IID_IPersistFile).Load(str(path), 0)
    return {
        "target": link.GetPath(shell.SLGP_RAWPATH)[0],
        "arguments": link.GetArguments(),
        "working_dir": link.GetWorkingDirectory(),
        "icon": link.GetIconLocation()[0],
        "description": link.GetDescription(),
    }
