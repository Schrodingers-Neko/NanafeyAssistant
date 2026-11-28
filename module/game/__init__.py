from module.config import cfg
from module.config.platform import ControlBackend, get_control_backend
from module.logger import log
from module.game.base import GameControllerBase
from module.game.local import LocalGameController

local_game = LocalGameController(cfg=cfg, logger=log)


def _get_local_controller() -> GameControllerBase:
    local_game.reload_config(cfg)
    return local_game


_CONTROLLER_FACTORIES = {
    "local": _get_local_controller,
}


def get_game_controller(backend: ControlBackend | None = None) -> GameControllerBase:
    if backend is None:
        backend = get_control_backend(cfg)
    return _CONTROLLER_FACTORIES[backend]()
