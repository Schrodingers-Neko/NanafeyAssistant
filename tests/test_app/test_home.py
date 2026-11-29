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
    values = {"hnaunlocker_enable": True, "hnaunlocker_fps": 144, "hnaunlocker_fov": 5,
              "hnaunlocker_anti_fade": True}
    config = SimpleNamespace(get_value=lambda key, default=None: values.get(key, default))
    monkeypatch.setattr(unlocker, "resolve_path", lambda cfg: "C:/HNAUnlocker.exe")
    assert home_interface.unlocker_summary(config) == "HNAUnlocker · 144 FPS · 视场角 +5° · 防淡出"
    monkeypatch.setattr(unlocker, "resolve_path", lambda cfg: None)
    assert "未安装" in home_interface.unlocker_summary(config)
    values["hnaunlocker_enable"] = False
    assert "已关闭" in home_interface.unlocker_summary(config)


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


def test_failed_refresh_keeps_page_usable(home, qtbot):
    window, page = home()
    # The first refresh starts right after the page is built; the network is off in tests.
    qtbot.waitUntil(lambda: "无法获取" in page.newsCard.banner._message, timeout=5000)
    assert page.refreshButton.isEnabled() and page._content is None
    page.setStartEnabled(False)
    assert not page.launchPanel.startButton.isEnabled()
