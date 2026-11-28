"""用真实对话框验证每项更改都只作用于草稿。"""
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QPoint, QTimer, Qt
from PySide6.QtWidgets import QDialog, QWidget
from qfluentwidgets import Theme, qconfig, setTheme

from app.overview import shortcut_dialog as ui
from module.overview import shortcuts as sc
from module.localization import load_language, get_current_language
from tests.test_module.test_overview_shortcuts import Config


@pytest.fixture
def dialog(qtbot, monkeypatch):
    cfg = Config()
    monkeypatch.setattr(ui, "cfg", cfg)
    host = QWidget()
    qtbot.addWidget(host)
    host.resize(960, 720)
    host.show()
    box = ui.ShortcutEditDialog(host)
    box.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    yield box, cfg
    host.hide()


def select(combo, value):
    index = combo.findData(value)
    assert index >= 0
    combo.setCurrentIndex(index)
    combo.activated.emit(index)


def rename(dialog, name):
    dialog.nameEdit.setText(name)
    dialog.nameEdit.textEdited.emit(name)


def test_translated_title_and_unsupported_rows_survive_dialog_save(dialog):
    box, config = dialog
    config.values[sc.KEY] = [{"id": "currencywarsloop"}, {"id": "power"}]
    saved = sc.load_shortcuts(config)
    unsupported = saved[0]
    original = get_current_language()
    try:
        load_language("en_US")
        config.control_backend = "adb"
        other = ui.ShortcutEditDialog(box.parentWidget())
        assert other.nameEdit.text() == sc.display_name(unsupported.name) != unsupported.name
        assert unsupported.id not in other.actions and other.actionCombo.currentData() == unsupported.id
        assert other.validate()
        assert sc.load_shortcuts(config) == saved
    finally:
        load_language(original)


@pytest.mark.parametrize("theme", [Theme.LIGHT, Theme.DARK])
def test_dialog_list_and_panel_follow_theme(dialog, qtbot, theme):
    box, _ = dialog
    previous = qconfig.get(qconfig.themeMode)
    try:
        setTheme(theme, save=False)
        box.show()
        qtbot.wait(240)
        panel = box.widget.grab().toImage()
        viewport = box.tree.viewport()
        # The list is translucent. Sample the composited panel, including its background.
        points = (QPoint(16, 16), viewport.mapTo(box.widget, QPoint(8, viewport.height() - 8)))
        for point in points:
            color = panel.pixelColor(point * panel.devicePixelRatio())
            assert color.alpha() == 255 and (color.lightness() < 128) == (theme == Theme.DARK)
    finally:
        setTheme(previous, save=False)
