from PySide6.QtWidgets import QWidget

from app.content import companions_card
from module.hna import companions


class Config(dict):
    def get_value(self, key, default=None):
        return self.get(key, default)

    def set_value(self, key, value):
        self[key] = value


def test_the_card_lists_toggles_and_removes_programs(qtbot, monkeypatch, tmp_path):
    exe = tmp_path / "tool.exe"
    exe.write_bytes(b"")
    config = Config(game_companions=[{"path": str(exe)}, {"path": str(tmp_path / "gone.lnk")}])
    monkeypatch.setattr(companions_card, "cfg", config)
    parent = QWidget()
    qtbot.addWidget(parent)
    card = companions_card.CompanionsCard(parent)
    first, missing = card.rows
    assert first.closeBox.isVisibleTo(card) or not first.closeBox.isHidden()
    assert missing.closeBox.isHidden()  # A shortcut can't be closed with the game.
    assert "找不到这个文件" in missing.pathLabel.text()
    first.closeBox.setChecked(True)
    first.switch.setChecked(False)
    assert companions.load(config)[0] == companions.Companion(str(exe), False, True)
    missing.removeButton.click()
    assert [c.path for c in companions.load(config)] == [str(exe)] and len(card.rows) == 1
