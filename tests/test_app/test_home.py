from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import QWidget

from app.home import background as bg
from module.hna import content


def test_cover_rect_crops_the_centre_without_distortion():
    rect = bg.cover_rect(QSize(2000, 1000), QSize(1000, 1000))
    assert (rect.x(), rect.y(), rect.width(), rect.height()) == (500, 0, 1000, 1000)
    rect = bg.cover_rect(QSize(1000, 1000), QSize(1000, 500))
    assert (rect.x(), rect.y(), rect.width(), rect.height()) == (0, 250, 1000, 500)
    assert bg.cover_rect(QSize(0, 0), QSize(10, 10)).isEmpty()


def image_file(tmp_path, name, color):
    image = QImage(64, 32, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    path = tmp_path / name
    image.save(str(path))
    return str(path)


def test_custom_image_wins_and_broken_one_falls_back(qtbot, tmp_path, monkeypatch):
    official = image_file(tmp_path, "official.png", "red")
    custom = image_file(tmp_path, "custom.png", "blue")
    values = {"home_background_path": custom}
    monkeypatch.setattr(bg, "cfg", SimpleNamespace(get_value=lambda key, default=None: values.get(key, default)))
    background = bg.HomeBackground()
    background.setOfficial(official)
    assert background.source == custom
    sharp, blurred = background.pixmaps(QSize(100, 50))
    assert sharp.size() == QSize(100, 50) and blurred.size() == QSize(100, 50)

    (tmp_path / "custom.png").write_bytes(b"not an image")
    values["home_background_path"] = custom
    background._source = ""  # Force a reload of the now-broken file.
    background.reload()
    assert background.source == official

    background.setOfficial("")
    values["home_background_path"] = ""
    background.reload()
    assert not background.available and background.pixmaps(QSize(10, 10)) == (None, None)


def test_unlocker_summary_describes_what_start_game_applies(monkeypatch):
    from app import home_interface
    from module.hna import unlocker
    values = {"hnaunlocker_enable": True, "hnaunlocker_risk_accepted": True, "hnaunlocker_fps": 144, "hnaunlocker_fov": 5,
              "hnaunlocker_anti_fade": True}
    config = SimpleNamespace(get_value=lambda key, default=None: values.get(key, default))
    monkeypatch.setattr(unlocker, "resolve_path", lambda cfg: "C:/HNAUnlocker.exe")
    assert home_interface.unlocker_summary(config) == "HNAUnlocker · 144 FPS · 视场角 +5° · 反虚化"
    monkeypatch.setattr(unlocker, "resolve_path", lambda cfg: None)
    assert "未安装" in home_interface.unlocker_summary(config)
    values["hnaunlocker_enable"] = False
    assert "未启用" in home_interface.unlocker_summary(config)


def test_banner_carousel_cycles_and_skips_missing_images(qtbot):
    from app.home.widgets import BannerView
    view = BannerView()
    qtbot.addWidget(view)
    red = QPixmap(10, 10)
    red.fill(QColor("red"))
    view.setBanners([(red, "https://a"), (None, "https://broken"), (red, "https://b")])
    assert view.count() == 2 and view.timer.isActive()
    view.next()
    assert view.currentIndex() == 1
    view.next()
    assert view.currentIndex() == 0
    view.previous()
    assert view.currentIndex() == 1
    view.setBanners([(red, "")])
    assert not view.timer.isActive()


class FakeWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.startGame = Mock()


@pytest.fixture
def home(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(content, "cache_dir", lambda: str(tmp_path))
    monkeypatch.setattr(bg, "_instance", None)
    from module.hna import unlocker
    monkeypatch.setattr(unlocker, "resolve_path", lambda config: None)  # Never this PC's own HNAUnlocker.
    # A game is set up, as on most PCs, and never this PC's own: with none, the big button installs
    # one, and clicking it opens the install dialog (a CI runner has no game).
    from module.hna import game_files
    game = tmp_path / "game"
    game.mkdir()
    monkeypatch.setattr(game_files, "game_folder", lambda config: str(game))

    def build():
        window = FakeWindow()
        qtbot.addWidget(window)
        from app.home_interface import HomeInterface
        page = HomeInterface(window)
        page.resize(1000, 700)
        return window, page
    return build


def test_cached_content_shows_without_network(home, tmp_path):
    cached = content.HomeContent(posts=(content.Post("POST_TYPE_INFO", "缓存的资讯", "https://x", "11/23"),),
                                 fetched_at=1.0)
    content.save(cached, str(tmp_path))
    window, page = home()
    assert page._content == cached
    assert page.newsCard.rows[0].isVisibleTo(page.newsCard) and page.newsCard.rows[0]._full == "缓存的资讯"
    page.launchPanel.startButton.click()
    window.startGame.assert_called_once()


def test_no_game_offers_to_install_it(home, monkeypatch):
    from module.hna import game_files
    monkeypatch.setattr(game_files, "game_folder", lambda config: None)
    window, page = home()
    assert page.launchPanel.mode == "install" and page.launchPanel.startButton.text() == "安装游戏"


def test_failed_refresh_keeps_page_usable(home, qtbot):
    window, page = home()
    # The first refresh starts right after the page is built; the network is off in tests.
    qtbot.waitUntil(lambda: "无法获取" in page.newsCard.banner._message, timeout=5000)
    assert page.refreshButton.isEnabled() and page._content is None
    page.setStartEnabled(False)
    assert not page.launchPanel.startButton.isEnabled()


def test_toolbar_shows_social_links_tinted_with_red_dot(qtbot, monkeypatch):
    from app.home import widgets
    toolbar = widgets.HomeToolbar()
    qtbot.addWidget(toolbar)
    white = QPixmap(24, 24)
    white.fill(QColor("white"))
    social = content.Social("https://cdn.example/a.png", (content.SocialLink("助手", "https://help.example/"),),
                            "测试反馈", True)
    missing = content.Social("https://cdn.example/missing.png", (content.SocialLink("x", "https://x"),))
    toolbar.setSocials((social, missing), {social.icon: white})
    assert len(toolbar._socials) == 1  # An icon that didn't download is skipped.
    button = toolbar._socials[0]
    assert button.highlight and "测试反馈" in button.toolTip()
    opened = []
    monkeypatch.setattr(widgets, "open_link", opened.append)
    button.click()
    assert opened == ["https://help.example/"]
    assert not toolbar.redeemButton.isEnabled()  # Redeem codes arrive with the official release.


def test_theme_overlay_only_over_the_official_background(qtbot, tmp_path, monkeypatch):
    official = image_file(tmp_path, "official.png", "red")
    theme = image_file(tmp_path, "theme.png", "white")
    custom = image_file(tmp_path, "custom.png", "blue")
    values = {"home_background_path": ""}
    monkeypatch.setattr(bg, "cfg", SimpleNamespace(get_value=lambda key, default=None: values.get(key, default)))
    background = bg.HomeBackground()
    background.setOfficial(official, theme)
    assert background.overlay(QSize(80, 40)).size() == QSize(80, 40)
    values["home_background_path"] = custom
    background.reload()
    assert background.overlay(QSize(80, 40)) is None


def test_folder_background_is_a_slideshow_that_skips_broken_pictures(qtbot, tmp_path, monkeypatch):
    official = image_file(tmp_path, "official.png", "red")
    folder = tmp_path / "slides"
    folder.mkdir()
    a, b = image_file(folder, "a.png", "blue"), image_file(folder, "b.jpg", "green")
    (folder / "c.png").write_bytes(b"not an image")
    (folder / "notes.txt").write_text("not a picture")
    values = {"home_background_path": str(folder)}
    monkeypatch.setattr(bg, "cfg", SimpleNamespace(get_value=lambda key, default=None: values.get(key, default)))
    monkeypatch.setattr(bg.random, "randrange", lambda n: 0)
    assert bg.custom_path() == str(folder) and bg.folder_images(str(folder))[-1].endswith("c.png")
    background = bg.HomeBackground()
    background.setOfficial(official)
    assert background.source == a and background._timer.isActive()
    background.next()
    assert background.source == b
    background.next()  # c.png can't be read: on to a.png.
    assert background.source == a
    (folder / "a.png").unlink()  # Each step rescans the folder.
    background.next()
    assert background.source == b
    for name in ("b.jpg", "c.png"):
        (folder / name).unlink()
    background.next()  # An empty folder: back to the official art.
    assert background.source == official and not background._timer.isActive()
    assert bg.custom_path() == ""


def test_video_player_starts_lazily_and_falls_back_on_error(qtbot):
    from app.home.video import HomeVideo
    video = HomeVideo()
    video.setActive(True)
    assert video._player is None  # Nothing to play: QtMultimedia isn't even loaded.
    video._frame = QImage(4, 4, QImage.Format.Format_RGB32)
    with qtbot.waitSignal(video.frameReady):
        video._error("decode", "bad file")
    assert video.failed and video.frame.isNull()
    video._frame = QImage(4, 4, QImage.Format.Format_RGB32)
    video.stop()
    assert video.frame.isNull() and not video._active


def test_window_plays_video_only_when_it_can_be_seen(monkeypatch):
    from app import main_window as module
    from app.home import video as video_module
    calls = []
    fake = SimpleNamespace(stop=lambda: calls.append("stop"), setActive=lambda active: calls.append(active))
    monkeypatch.setattr(video_module, "home_video", lambda: fake)
    home = object()
    values = {"home_video_background": True}
    monkeypatch.setattr(module, "cfg", SimpleNamespace(get_value=lambda key, default=None: values.get(key, default)))
    monkeypatch.setattr(bg, "custom_path", lambda config=None: "")
    window = SimpleNamespace(isVisible=lambda: True, isMinimized=lambda: False, launcherInterface=home,
                             stackedWidget=SimpleNamespace(currentWidget=lambda: home))
    module.MainWindow.updateHomeVideo(window)
    window.isMinimized = lambda: True
    module.MainWindow.updateHomeVideo(window)
    window.isMinimized = lambda: False
    window.stackedWidget = SimpleNamespace(currentWidget=lambda: object())
    module.MainWindow.updateHomeVideo(window)
    monkeypatch.setattr(bg, "custom_path", lambda config=None: "C:/mine.png")
    module.MainWindow.updateHomeVideo(window)
    values["home_video_background"] = False
    monkeypatch.setattr(bg, "custom_path", lambda config=None: "")
    module.MainWindow.updateHomeVideo(window)
    assert calls == [True, False, False, "stop", "stop"]


def test_home_switches_source_and_drops_late_results(home, tmp_path, monkeypatch):
    from app import home_interface
    from module.hna import servers
    cn = content.HomeContent(posts=(content.Post("POST_TYPE_INFO", "国服资讯", "https://x"),), fetched_at=1.0)
    glob = content.HomeContent(posts=(content.Post("POST_TYPE_INFO", "Global news", "https://y"),), fetched_at=1.0)
    content.save(cn, str(tmp_path), server=servers.CN, language="zh-cn")
    content.save(glob, str(tmp_path), server=servers.GLOBAL, language="en-us")
    source = [(servers.CN, "zh-cn")]
    monkeypatch.setattr(home_interface, "content_source", lambda config=None: source[0])
    window, page = home()
    assert page.newsCard.rows[0]._full == "国服资讯"

    source[0] = (servers.GLOBAL, "en-us")
    page.sourceChanged()
    assert page.newsCard.rows[0]._full == "Global news"
    late = content.Refresh(cn, True)
    late.source = (servers.CN, "zh-cn")
    page._loaded(late)
    assert page.newsCard.rows[0]._full == "Global news"  # The old server's answer isn't shown.


def test_gacha_page_is_a_placeholder_until_history_can_be_read(qtbot):
    from module.gacha import NEXUS_ANIMA_SUPPORTED
    from app.gacha.placeholder import GachaPlaceholder
    assert not NEXUS_ANIMA_SUPPORTED  # PLAN.md S3: the beta's history is an in-game screen.
    page = GachaPlaceholder()
    qtbot.addWidget(page)
    page.show()
    assert page.objectName() == "warpInterface"  # Same route: links and search keep working.
    assert "UIGF" in page.planned.text() and not page.mascot.pixmap().isNull()


def test_home_background_card_offers_an_image_or_a_slideshow_folder(qtbot, tmp_path, page_config, content_window,
                                                                    monkeypatch):
    from qfluentwidgets import RoundMenu
    from app.setting_interface import SettingInterface
    from app.content.settings import appearance
    folder = tmp_path / "slides"
    folder.mkdir()
    image_file(folder, "a.png", "blue")
    cfg = page_config("home_background_path: ''\n")
    page = SettingInterface(content_window)
    qtbot.addWidget(page)
    card = page.pages["appearance"].host.homeBackgroundCard
    assert card.contentLabel.text() == "游戏官方背景"
    menus = []
    monkeypatch.setattr(RoundMenu, "exec", lambda menu, *args, **kwargs: menus.append(menu))
    monkeypatch.setattr(appearance.QFileDialog, "getExistingDirectory", lambda *args: str(folder))
    card.leftButton.click()
    assert [action.text() for action in menus[0].actions()] == ["选择图片", "选择文件夹轮播"]
    menus[0].actions()[1].trigger()
    assert cfg.get_value("home_background_path") == str(folder)
    assert card.contentLabel.text() == f"{folder}（轮播，每 5 分钟换一张）"
    card.rightButton.click()
    assert cfg.get_value("home_background_path") == "" and card.contentLabel.text() == "游戏官方背景"


def test_home_asks_before_hnaunlocker_first_touches_the_game(qtbot, page_config, risk_answers, monkeypatch):
    from unittest.mock import Mock
    import app.home_interface as home
    from module.hna import unlocker
    cfg = page_config("hnaunlocker_enable: true\n")
    monkeypatch.setattr(unlocker, "resolve_path", lambda config: "C:/HNAUnlocker.exe")
    assert home.unlocker_unconfirmed()  # Installed and on, never confirmed: the label asks first.

    view = SimpleNamespace(refreshLaunchPanel=Mock())
    risk_answers.answers.append(False)  # 不启用: HNAUnlocker goes off and the label says so.
    assert not home.HomeInterface._confirmUnlocker(view)
    assert cfg.get_value("hnaunlocker_enable") is False and not home.unlocker_unconfirmed()

    cfg.set_value("hnaunlocker_enable", True)
    risk_answers.answers.append(True)
    assert home.HomeInterface._confirmUnlocker(view)
    assert unlocker.active(cfg) and not home.unlocker_unconfirmed()
    assert len(risk_answers.shown) == 2

    cfg.set_value("hnaunlocker_risk_accepted", False)
    monkeypatch.setattr(unlocker, "resolve_path", lambda config: None)
    assert not home.unlocker_unconfirmed()  # Not installed: installing asks instead.


def test_start_game_asks_once_then_starts_either_way(qtbot, page_config, risk_answers, monkeypatch):
    from unittest.mock import Mock
    import app.home_interface as home
    from module.hna import unlocker
    cfg = page_config("hnaunlocker_enable: true\n")
    monkeypatch.setattr(unlocker, "resolve_path", lambda config: "C:/HNAUnlocker.exe")
    window = SimpleNamespace(startGame=Mock())
    view = SimpleNamespace(launchPanel=SimpleNamespace(mode="start"), _window=window, refreshLaunchPanel=Mock(),
                           monitor=SimpleNamespace(unlocker_unconfirmed=home.unlocker_unconfirmed))
    view._confirmUnlocker = lambda: home.HomeInterface._confirmUnlocker(view)

    risk_answers.answers.append(False)
    home.HomeInterface._startClicked(view)
    window.startGame.assert_called_once()  # Started directly, without HNAUnlocker.
    assert cfg.get_value("hnaunlocker_enable") is False

    home.HomeInterface._startClicked(view)  # Off now: no second question.
    assert len(risk_answers.shown) == 1 and window.startGame.call_count == 2
