from copy import deepcopy
from dataclasses import replace
from unittest.mock import Mock

import pytest

from module.overview import shortcuts as sc
from module.overview.types import Shortcut, ShortcutAction
from module.task_catalog import BY_ID


class Config:
    control_backend = "local"
    ui_profile = "pc_1080"

    def __init__(self, **values):
        self.values = values
        self.writes = []

    def get_value(self, key, default=None):
        return self.values.get(key, default)

    def set_value(self, key, value):
        self.writes.append(key)
        self.values[key] = value


def test_invalid_shortcuts_use_fallbacks_without_writing():
    cfg = Config(overview_shortcuts=[None, {"id": "screenshot", "icon": {}}])
    items = sc.load_shortcuts(cfg)
    assert items == (Shortcut("screenshot", "游戏截图", sc.icon_for("screenshot")),) and not cfg.writes
    cfg.values[sc.KEY] = "broken"
    assert sc.load_shortcuts(cfg) == sc.defaults() and not cfg.writes


def test_failed_save_keeps_draft_for_retry(monkeypatch):
    cfg = Config(overview_shortcuts=[])
    editor = sc.ShortcutEditor(cfg)
    editor.reset()
    with monkeypatch.context() as patch:
        patch.setattr(cfg, "set_value", Mock(side_effect=OSError("只读")))
        with pytest.raises(OSError):
            editor.save()
    assert editor.items == list(sc.defaults()) and cfg.values[sc.KEY] == []
    editor.save()
    assert sc.load_shortcuts(cfg) == sc.defaults() and cfg.writes == [sc.KEY]


def test_first_save_with_two_file_backed_editors(tmp_path):
    from module.config.config import Config as FileConfig

    path = tmp_path / "config.yaml"
    path.write_text("overview_shortcuts: []\nhome_cards: [{task_id: power, title: 旧版按钮}]\n", encoding="utf-8")

    def reader():
        config = FileConfig.__new__(FileConfig)
        FileConfig.__init__(config, "assets/config/version.txt", "assets/config/config.example.yaml", str(path))
        return config

    first, second = reader(), reader()
    initial = path.read_bytes()
    a, b = sc.ShortcutEditor(first), sc.ShortcutEditor(second)
    assert sc.display_shortcuts(first) == ()
    assert path.read_bytes() == initial and not (tmp_path / ".overview-shortcuts.lock").exists()
    a.add(sc.defaults()[0])
    b.add(sc.defaults()[1])
    a.save()
    with pytest.raises(ValueError):
        b.save()
    assert b.items == [sc.defaults()[1]]
    stored = reader()
    assert sc.load_shortcuts(stored) == (sc.defaults()[0],)
    assert "home_cards" not in stored.yaml.load(path)
    editor = sc.ShortcutEditor(stored)
    editor.reset()
    editor.save()
    assert stored.yaml.load(path)[sc.KEY] is None and sc.load_shortcuts(reader()) == sc.defaults()
