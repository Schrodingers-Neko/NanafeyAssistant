from copy import deepcopy
import subprocess
import sys
from types import SimpleNamespace

import pytest

from module.config import cfg
from module.config.config import Config
from module.settings_registry import SETTINGS, Scope
from module.setup import state, tasks


def test_untouched_uses_original_values_for_every_registered_key(monkeypatch):
    defaults = deepcopy(cfg._account_defaults)
    config = Config.__new__(Config)
    config._account_defaults = defaults
    config.config = deepcopy(defaults)
    monkeypatch.setenv("MARCH7TH_AFTER_FINISH", "Shutdown")
    monkeypatch.setenv("MARCH7TH_DESKTOP_TWIN", "1")
    assert state.untouched(config)
    for item in SETTINGS:
        for key in item.keys:
            config.config[key] = object()
            ignored = key in ("game_path", "launcher_path") or item.key_scope(key) == Scope.STATE
            assert state.untouched(config) == ignored, key
            config.config[key] = defaults[key]


def test_setup_data_can_be_imported_without_qt_or_live_config():
    subprocess.run([sys.executable, "-c", """
import sys
from module.setup import state, tasks, run_plan
from utils import game_search
assert not {"PySide6", "qfluentwidgets", "module.config"} & sys.modules.keys()
"""], check=True)
