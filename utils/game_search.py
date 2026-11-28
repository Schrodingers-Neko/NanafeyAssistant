"""桌面端游戏路径识别（Honkai: Nexus Anima）。导入本模块不会访问系统或加载配置。"""
import ntpath
import os
import sys
from dataclasses import dataclass

GAME_EXE = "NexusAnima.exe"


def _installed():
    from module.hna.discovery import installed_clients

    return installed_clients()


def detect_game_path(config):
    """配置的路径不存在时，保存找到的第一个已安装客户端。"""
    if not os.path.exists(config.game_path):
        for path in _installed():
            if os.path.isfile(path):
                config.set_value("game_path", os.path.abspath(path))
                break


def detect_launcher_path(config):
    """配置的启动器路径不存在时，使用游戏目录上两级的 launcher.exe。"""
    if os.path.exists(config.launcher_path):
        return None
    game_path = config.game_path
    if not game_path or not os.path.isfile(game_path):
        return False
    # <launcher dir>\games\NexusAnima Game\NexusAnima.exe
    launcher = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(game_path))), "launcher.exe")
    if os.path.isfile(launcher):
        config.set_value("launcher_path", os.path.abspath(launcher))
        return True
    return False


@dataclass(frozen=True)
class Found:
    path: str
    source: str


def _running_paths():
    import psutil

    for process in psutil.process_iter(["name", "exe"]):
        if (process.info.get("name") or "").lower() == GAME_EXE.lower():
            yield process.info.get("exe")


def path_key(path):
    return ntpath.normcase(ntpath.normpath(path))


def epic_managed(path, records=None):
    """Nexus Anima has no Epic release; kept for callers shared with the setup wizard."""
    return False


def search_games(configured) -> list[Found]:
    if sys.platform != "win32":
        return []
    found = {}
    sources = (("configured", lambda: (configured,)), ("running", _running_paths), ("installed", _installed))
    for source, paths in sources:
        try:
            for path in paths():
                if not path or not os.path.isfile(path) or ntpath.basename(path).lower() != GAME_EXE.lower():
                    continue
                key = path_key(os.path.abspath(path))
                if key not in found:
                    found[key] = Found(os.path.abspath(path), source)
        except Exception:
            continue
    return list(found.values())
