import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QWidget
from qfluentwidgets import ExpandSettingCard, SettingCard
from ruamel.yaml import YAML

from app.content import PageHost, build_page
from app.content.base import card_for, setting_for
from app.content.settings_state import config_events, defaults_for, is_modified, reset_reason, restore_default
from app.content.visibility import page_visible, section_visible, setting_visible
from module.config import cfg
from module.content_pages import PAGES
from module.settings_registry import SETTINGS, Scope, find_setting


@pytest.fixture
def pages(qtbot, tmp_path, monkeypatch):
    config = YAML(typ="safe").load(Path(cfg.example_path))
    config.update(control_backend="local", ui_profile="pc_1080", auto_detect_game_hotkeys_enable=False)
    monkeypatch.setattr(cfg, "config", config)
    monkeypatch.setattr(cfg, "config_path", str(tmp_path / "config.yaml"))
    # Constructing OS controls must never touch the user's scheduled tasks or enumerate a device.
    from app.card import autostart_setting_card as startup
    from utils import uac_free
    monkeypatch.setattr(startup.AutostartSettingCard, "refreshState", lambda *args: None)
    monkeypatch.setattr(uac_free, "is_enabled", lambda: False)
    window = QWidget()
    qtbot.addWidget(window)
    window.refreshBackendTasks = Mock()
    hosts = {}
    for page in PAGES:
        if page.kind != "page":
            host = PageHost(window, QWidget(window))
            build_page(page.id, host)
            hosts[page.id] = host
    return window, hosts


def test_external_reload_emits_actual_keys(pages):
    _, hosts = pages
    cfg.save_config()
    path = Path(cfg.config_path)
    data = YAML(typ="safe").load(path)
    data["play_audio"] = not data["play_audio"]
    with path.open("w", encoding="utf-8") as stream:
        YAML().dump(data, stream)
    from PySide6.QtTest import QSignalSpy
    spy = QSignalSpy(config_events().changed)
    cfg._load_config(save=False)
    assert any("play_audio" in spy.at(i)[0] for i in range(spy.count()))
    assert hosts["after_run"].playAudioCard.switchButton.isChecked() == data["play_audio"]


def test_notify_workers_use_drafts_and_one_recipient(pages, qtbot, monkeypatch):
    from app.content import notify_model
    from module.notification import channels, results
    from module.notification.qqbot import QqBotOpenIdBinder
    window, _ = pages
    model = notify_model.NotifyModel(window)
    sent = []
    def send(config, channel_id, draft):
        sent.append((channel_id, dict(draft)))
        return results.Delivery("sample", True)
    monkeypatch.setattr(channels, "send_test", send)
    with qtbot.waitSignal(model.testFinished) as event:
        assert model.test("telegram", {"notify_telegram_token": "unsaved"})
        assert not model.test("telegram", {})
    assert event.args == ["telegram", True, "发送成功"]
    assert len(sent) == 1 and sent[0][0] == "telegram"
    assert sent[0][1]["notify_telegram_token"] == "unsaved" and not cfg.notify_telegram_token
    monkeypatch.setattr(notify_model.MessageBox, "exec", lambda _: True)
    monkeypatch.setattr(QqBotOpenIdBinder, "capture", lambda *args: "sample-id")
    with qtbot.waitSignal(model.bound) as event:
        assert model.bind_qq("user", {"notify_qqbot_appid": "sample", "notify_qqbot_client_secret": "draft"})
    assert event.args == [True, "notify_qqbot_openid", "sample-id"] and not cfg.notify_qqbot_openid
    assert not model.binding_pending


def test_catalog_icon_names_exist():
    from qfluentwidgets import FluentIcon
    from app.common.icon import BrandIcon, UiIcon
    from app.content.backend import options
    from module.channel_catalog import CHANNELS
    from module.navigation import TOP_PAGES
    from module.tool_catalog import TOOLS

    icons = {entry.icon for entry in (*PAGES, *CHANNELS, *TOOLS, *options())}
    icons.update(icon for _, _, icon in TOP_PAGES.values())
    enums = {"FIF": FluentIcon, "UiIcon": UiIcon, "BrandIcon": BrandIcon}
    for icon in icons:
        family, member = icon.split(".")
        assert member in enums[family].__members__, icon


@pytest.mark.parametrize("card_name, key, changed", [("hnaFpsCard", "hnaunlocker_fps", 200), ("hnaFovCard", "hnaunlocker_fov", 45)])
def test_restore_default_moves_slider_handle(pages, card_name, key, changed):
    # qfluentwidgets positions the handle from the slider's own valueChanged; a blocked reset left it behind.
    _, hosts = pages
    card = getattr(hosts["game"], card_name)
    card.slider.resize(268, 24)
    default = card.slider.value()
    card.slider._adjustHandlePos()
    default_x = card.slider.handle.x()
    card.slider.setValue(changed)
    assert cfg.get_value(key) == changed and card.slider.handle.x() != default_x
    assert restore_default(find_setting(key), hosts["game"])
    assert cfg.get_value(key) == default and card.slider.value() == default
    assert card.slider.handle.x() == default_x
    assert card.valueLabel.text() == str(default)
