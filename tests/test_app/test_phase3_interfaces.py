"""Integration through the desktop pages, with external operations replaced at their boundaries."""
from math import ceil
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import QApplication
from qfluentwidgets import PushButton, getFont, qconfig

from app.common.design_tokens import EVERNIGHT_RED
from module import localization
from module.config import cfg
from tests.test_app.test_language_switch import window, switch_language


@pytest.fixture
def editable(window, monkeypatch):
    for method in ("set_value", "set_values"):
        monkeypatch.setattr(cfg, method, getattr(type(cfg), method).__get__(cfg))
    return window


def test_search_shortcut_sidebar_keyboard_filters_and_empty_state(window, qtbot):
    window.stackedWidget.setAnimationEnabled(False)
    QApplication.setActiveWindow(window)
    qtbot.keyClick(window, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    qtbot.waitUntil(lambda: window._search_popup is not None and window._search_popup.isVisible())
    popup = window._search_popup
    popup.input.setText("本地操作模式")
    qtbot.waitUntil(lambda: bool(popup.rows))
    from app.search_popup import result_group
    groups = list(dict.fromkeys(map(result_group, popup.results)))
    assert [r.result for r in popup.rows] == sorted(popup.results, key=lambda r: groups.index(result_group(r)))
    assert len({row.result.kind for row in popup.rows}) >= 1
    assert popup.rows[0].result.link == "setting:local_control_mode"
    qtbot.keyClick(popup.input, Qt.Key.Key_Down)
    assert popup.selected == 1
    qtbot.keyClick(popup.input, Qt.Key.Key_Up)
    assert popup.selected == 0
    qtbot.keyClick(popup.input, Qt.Key.Key_Tab)
    assert popup.filter == "setting"
    assert all(row.result.kind in ("setting", "category") for row in popup.rows)
    qtbot.mouseClick(popup.pills["doc"], Qt.MouseButton.LeftButton)
    assert popup.rows and all(row.result.kind == "doc" for row in popup.rows)
    qtbot.keyClick(popup.input, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: window.stackedWidget.currentWidget() is window.helpInterface)
    assert popup.isHidden()
    qtbot.mouseClick(window.searchBox, Qt.MouseButton.LeftButton)
    assert popup.isVisible()
    popup.input.setText("zzzz-no-such-item")
    qtbot.waitUntil(lambda: popup.empty.isVisible())
    assert popup.selected == -1 and not popup.rows and popup.suggestionRow.count() > 1
    qtbot.keyClick(popup.input, Qt.Key.Key_Escape)
    assert popup.isHidden()
    window.openSearch()
    popup.input.setText("抽卡")
    # A fast Enter must use the new query, even before the debounce timer fires.
    qtbot.keyClick(popup.input, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: window.stackedWidget.currentWidget() is window.warpInterface)


@pytest.mark.parametrize("window", [{"test_tray": True}], indirect=True)
def test_tray_opens_current_settings_and_twin_disables_new_pages(window, monkeypatch):
    monkeypatch.setattr(window.runController, "setDesktopTwinHosting", Mock())
    monkeypatch.setattr(window.toolsInterface, "setDesktopTwinHosting", Mock())
    monkeypatch.setattr(cfg, "is_config_changed", lambda: False)
    monkeypatch.setattr(cfg, "writes_suspended", False)
    window.stackedWidget.setAnimationEnabled(False)
    window.switchTo(window.taskInterface)
    action = next(a for a in window.tray_icon.contextMenu().actions() if a.text() == localization.tr("设置"))
    window.setDesktopTwinHosting(True)
    try:
        assert all(not w.isEnabled() for w in (window.settingInterface, window.taskInterface,
                                                window.accountsInterface, window.warpInterface))
        from module.gacha import NEXUS_ANIMA_SUPPORTED
        if NEXUS_ANIMA_SUPPORTED:  # Otherwise 抽卡记录 is a placeholder without import/export buttons.
            assert not window.warpInterface.transferButton.isEnabled()
        assert not action.isEnabled() and window._desktop_twin_notice.isVisible()
    finally:
        window.setDesktopTwinHosting(False)
    action.trigger()
    assert window.stackedWidget.currentWidget() is window.settingInterface
    assert all(w.isEnabled() for w in (window.taskInterface, window.accountsInterface, window.warpInterface))


def test_channel_dialog_validation_test_send_save_and_qq_binding(editable, qtbot, monkeypatch):
    from app.content import notify_model
    from app.pages.notify import ChannelDialog
    from module.notification import channels, results
    from module.notification.qqbot import QqBotOpenIdBinder
    w = editable
    monkeypatch.setattr(notify_model, "init_notifiers", Mock())
    test_send = Mock(return_value=results.Delivery("", True))
    monkeypatch.setattr(channels, "send_test", test_send)
    dialog = ChannelDialog(w.notifyModel, "telegram", w)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.yesButton.click()
    assert dialog.errors["notify_telegram_token"].isVisible() and dialog.isVisible()
    dialog.editors["notify_telegram_token"][1].setText("test-token")
    dialog.editors["notify_telegram_userid"][1].setText("12345")
    with qtbot.waitSignal(w.notifyModel.testFinished):
        dialog.testButton.click()
    assert test_send.call_args.args[2]["notify_telegram_userid"] == "12345"
    assert dialog.testButton.isEnabled() and dialog.testResult.text()
    assert not cfg.notify_telegram_token
    dialog.yesButton.click()
    qtbot.waitUntil(dialog.isHidden)
    assert cfg.notify_telegram_token == "test-token"
    assert "telegram" in w.settingInterface.pages["notify"].channels.rows
    qq = ChannelDialog(w.notifyModel, "qqbot", w)
    qtbot.addWidget(qq)
    qq.show()
    qq.editors["notify_qqbot_appid"][1].setText("appid")
    qq.editors["notify_qqbot_client_secret"][1].setText("test-secret")
    monkeypatch.setattr(notify_model.MessageBox, "exec", lambda _: True)
    monkeypatch.setattr(QqBotOpenIdBinder, "capture", lambda self, mode, code: "demo-recipient")
    bind = next(b for b in qq.findChildren(PushButton) if b.text() == localization.tr("自动绑定单聊用户"))
    with qtbot.waitSignal(w.notifyModel.bound):
        bind.click()
        assert w.notifyModel.binding_pending and not w._can_replace_settings()
    assert qq.editors["notify_qqbot_openid"][1].text() == "demo-recipient"
    assert not cfg.notify_qqbot_openid
    qq.cancelButton.click()


def test_channel_can_be_removed_from_the_list(editable, qtbot, monkeypatch):
    from app.content import notify_model
    from app.pages import notify
    w = editable
    monkeypatch.setattr(notify_model, "init_notifiers", Mock())
    panel = w.settingInterface.pages["notify"].channels
    assert not w.notifyModel.save("telegram", {"notify_telegram_token": "test-token", "notify_telegram_userid": "12345"})
    qtbot.waitUntil(lambda: "telegram" in panel.rows)
    asked = []
    answers = iter([False, True])
    monkeypatch.setattr(notify.MessageBox, "exec", lambda box: asked.append(box.contentLabel.text()) or next(answers))
    qtbot.mouseClick(panel.rows["telegram"].removeButton, Qt.MouseButton.LeftButton)
    assert "telegram" in panel.rows and cfg.notify_telegram_token == "test-token"
    qtbot.mouseClick(panel.rows["telegram"].removeButton, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: "telegram" not in panel.rows)
    assert not cfg.notify_telegram_token and not cfg.notify_telegram_enable
    assert not panel.tiles["telegram"]._added and len(asked) == 2 and "填写的内容会一起清除" in asked[0]
    monkeypatch.setattr(w.notifyModel, "remove", lambda _: {"": "配置写入已暂停"})
    failed = Mock()
    monkeypatch.setattr(notify.InfoBar, "error", failed)
    answers = iter([True])
    panel._remove("winotify" if sys.platform == "win32" else "telegram")
    assert failed.call_args.args[1] == "配置写入已暂停"


def test_sidebar_search_text_is_never_cut(window):
    # The sidebar starts as icons; its search text shows in the expanded overlay (the ☰ button).
    window.navigationInterface.panel.expand(useAni=False)
    box = window.searchBox
    assert box.text() == "搜索功能、设置、帮助"
    if sys.platform == "win32":
        assert box.shownText() == box.text()
    metrics = QFontMetricsF(getFont(13))
    controls_width = box.width() - box._rects()[2].width()
    box.setFixedWidth(ceil(controls_width + metrics.horizontalAdvance(box.text())))
    assert box.shownText() == box.text()
    box.setFixedWidth(ceil(controls_width + metrics.horizontalAdvance("搜索")))
    assert box.shownText() == "搜索"


def test_default_window_size_matches_config():
    from ruamel.yaml import YAML
    from app.main_window import DEFAULT_WINDOW_HEIGHT, MIN_WINDOW_WIDTH
    example = YAML(typ="safe").load(Path(cfg.example_path))
    assert (example["window_width"], example["window_height"]) == (MIN_WINDOW_WIDTH, DEFAULT_WINDOW_HEIGHT)


def test_sidebar_is_icons_by_default_and_can_stay_expanded(window, qtbot):
    from qfluentwidgets.components.navigation.navigation_panel import NavigationDisplayMode
    from app import main_window as module
    panel = window.navigationInterface.panel
    assert panel.displayMode == NavigationDisplayMode.COMPACT
    assert window.navigationInterface.width() == module.SIDEBAR_COMPACT_WIDTH
    compact_minimum = window.minimumWidth()

    cfg.config["sidebar_style"] = "expanded"
    window.applySidebarStyle()
    qtbot.waitUntil(lambda: panel.displayMode == NavigationDisplayMode.EXPAND)
    assert window.minimumWidth() >= compact_minimum  # The page keeps the same room for its cards.

    cfg.config["sidebar_style"] = "compact"
    window.applySidebarStyle()
    qtbot.waitUntil(lambda: panel.displayMode == NavigationDisplayMode.COMPACT)
    assert window.minimumWidth() == compact_minimum
    # The account card and search shrink to an avatar and an icon, and still open their popups.
    assert window.accountNavCard.isCompacted and window.searchBox.isCompacted
