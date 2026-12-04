"""启用 HNAUnlocker is the master switch for every HNAUnlocker feature (Settings → 游戏与启动)."""
import sys

import pytest


@pytest.fixture(autouse=True)
def installed(monkeypatch):
    """HNAUnlocker counts as installed here (never this PC's own copy); `installed.path = None` uninstalls it."""
    from module.hna import unlocker
    state = type("Installed", (), {"path": "C:/HNAUnlocker/HNAUnlocker.exe"})()
    monkeypatch.setattr(unlocker, "resolve_path", lambda config: state.path)
    monkeypatch.setattr(unlocker, "file_version", lambda path: None)
    return state


@pytest.mark.skipif(sys.platform != "win32", reason="原生设置界面仅在 Windows 验证")
def test_switching_hnaunlocker_off_greys_out_its_settings(qtbot, page_config, content_window):
    import app.setting_interface as settings
    from module.localization import tr
    cfg = page_config("hnaunlocker_enable: true\nhnaunlocker_risk_accepted: true\nhnaunlocker_headless: false\n")
    page = settings.SettingInterface(content_window)
    page.showCategory("game")
    host = page.pages["game"].host
    master = host.hnaUnlockerCard
    assert master.card.titleLabel.text() == tr("启用 HNAUnlocker")
    children = [host.hnaFpsCard, host.hnaFovCard, host.hnaAntiFadeCard, host.hnaHeadlessCard,
                host.hnaAutoAttachCard, host.hnaExitWithGameCard]
    assert all(child.isEnabled() for child in children)

    master.switchButton.setChecked(False)
    assert cfg.get_value("hnaunlocker_enable") is False
    assert not any(child.isEnabled() for child in children)
    assert host.hnaInstallCard.isEnabled()  # HNAUnlocker can still be installed before turning it on.

    master.switchButton.setChecked(True)
    assert all(child.isEnabled() for child in children)
    host.hnaHeadlessCard.switchButton.setChecked(True)  # Headless always exits with the game.
    assert not host.hnaExitWithGameCard.isEnabled()


@pytest.mark.skipif(sys.platform != "win32", reason="原生设置界面仅在 Windows 验证")
def test_a_change_made_elsewhere_reaches_the_open_settings_page(qtbot, page_config, content_window):
    import app.setting_interface as settings
    cfg = page_config("hnaunlocker_enable: true\nhnaunlocker_risk_accepted: true\n")
    page = settings.SettingInterface(content_window)
    page.showCategory("game")
    host = page.pages["game"].host
    cfg.set_value("hnaunlocker_enable", False)  # Home's stop button turns it off this way.
    assert not host.hnaUnlockerCard.getSwitchState()
    assert not host.hnaFpsCard.isEnabled()


@pytest.mark.skipif(sys.platform != "win32", reason="原生设置界面仅在 Windows 验证")
def test_sliders_look_disabled_while_switched_off(qtbot, page_config, content_window):
    import app.setting_interface as settings
    page_config("hnaunlocker_enable: true\nhnaunlocker_risk_accepted: true\n")
    page = settings.SettingInterface(content_window)
    page.showCategory("game")
    host = page.pages["game"].host
    slider = host.hnaFpsCard.slider
    assert not slider.lightGrooveColor.isValid()  # Uses the theme color.

    host.hnaUnlockerCard.switchButton.setChecked(False)
    assert slider.lightGrooveColor.isValid() and slider.lightGrooveColor.saturation() == 0  # Grey.

    host.hnaUnlockerCard.switchButton.setChecked(True)
    assert not slider.lightGrooveColor.isValid()


@pytest.mark.skipif(sys.platform != "win32", reason="原生设置界面仅在 Windows 验证")
def test_turning_hnaunlocker_on_asks_about_its_risks_once(qtbot, page_config, content_window, risk_answers):
    import app.setting_interface as settings
    cfg = page_config("hnaunlocker_enable: false\n")
    page = settings.SettingInterface(content_window)
    page.showCategory("game")
    master = page.pages["game"].host.hnaUnlockerCard

    risk_answers.answers.append(False)  # 不启用
    master.switchButton.setChecked(True)
    assert len(risk_answers.shown) == 1
    assert not master.getSwitchState() and cfg.get_value("hnaunlocker_enable") is False
    assert not cfg.get_value("hnaunlocker_risk_accepted")

    risk_answers.answers.append(True)  # 我已了解，启用
    master.switchButton.setChecked(True)
    assert master.getSwitchState() and cfg.get_value("hnaunlocker_enable") is True
    assert cfg.get_value("hnaunlocker_risk_accepted") is True

    master.switchButton.setChecked(False)
    master.switchButton.setChecked(True)  # Confirmed once: no second dialog.
    assert len(risk_answers.shown) == 2 and master.getSwitchState()


@pytest.mark.skipif(sys.platform != "win32", reason="原生设置界面仅在 Windows 验证")
def test_everything_is_grey_until_hnaunlocker_is_installed(qtbot, page_config, content_window, installed):
    import app.setting_interface as settings
    from module.localization import tr
    cfg = page_config("hnaunlocker_enable: true\nhnaunlocker_risk_accepted: true\nhnaunlocker_headless: false\n")
    installed.path = None  # Never installed, or uninstalled from the program card.
    page = settings.SettingInterface(content_window)
    page.showCategory("game")
    host = page.pages["game"].host
    master = host.hnaUnlockerCard
    children = [host.hnaFpsCard, host.hnaFovCard, host.hnaAntiFadeCard, host.hnaHeadlessCard,
                host.hnaAutoAttachCard, host.hnaExitWithGameCard]
    assert not master.switchButton.isEnabled() and not any(child.isEnabled() for child in children)
    assert master.card.contentLabel.text() == tr("未安装 HNAUnlocker，安装后可用")
    assert host.hnaInstallCard.isEnabled()  # The way back.
    assert master.getSwitchState() and cfg.get_value("hnaunlocker_enable") is True  # Kept for later.

    installed.path = "C:/HNAUnlocker/HNAUnlocker.exe"  # Installed again.
    host.refresh_unlocker_options()
    assert master.switchButton.isEnabled() and all(child.isEnabled() for child in children)
    assert master.card.contentLabel.text() != tr("未安装 HNAUnlocker，安装后可用")
