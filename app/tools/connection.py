"""Game connection settings shown in the desktop UI."""
from types import SimpleNamespace

from module.config import cfg
from module.config.platform import get_control_backend, get_ui_profile


def display_connection(config=None):
    """构建界面用的连接设置。保留原配置，等待用户修正无效值。"""
    config = cfg if config is None else config
    error = None
    try:
        backend = get_control_backend(config)
    except ValueError as exc:
        backend = "local"
        error = str(exc)
    try:
        profile = get_ui_profile(config).name
    except ValueError as exc:
        profile = "pc_1080"
        error = error or str(exc)
    return SimpleNamespace(control_backend=backend, ui_profile=profile, error=error)


def current_backend(config=None):
    return display_connection(config).control_backend


def backend_changes(backend, config=None):
    """Settings to write when switching the game backend. Only the local client exists, so a hand-edited
    invalid value is reset and nothing else changes."""
    config = cfg if config is None else config
    changes = {}
    if config.get_value("control_backend") not in (None, "local"):
        changes["control_backend"] = None
    if config.get_value("ui_profile") not in (None, "pc_1080"):
        changes["ui_profile"] = None
    return changes
