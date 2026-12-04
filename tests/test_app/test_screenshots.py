from types import SimpleNamespace

from PIL import Image
from PySide6.QtWidgets import QWidget

from app.content import screenshots


class Config(dict):
    def get_value(self, key, default=None):
        return self.get(key, default)


def test_gallery_lists_pictures_and_loads_thumbnails(qtbot, monkeypatch, tmp_path):
    for name in ("a.png", "b.png"):
        Image.new("RGB", (320, 180), "green").save(tmp_path / name)
    monkeypatch.setattr(screenshots, "cfg", Config(screenshot_folder=str(tmp_path)))
    window = QWidget()
    window.resize(1200, 800)
    qtbot.addWidget(window)
    dialog = screenshots.GalleryDialog(window)
    assert dialog.list.count() == 2 and dialog.emptyLabel.isHidden()
    qtbot.waitUntil(lambda: all(not dialog.list.item(i).icon().isNull() for i in range(2)), timeout=3000)
    dialog.reject()


def test_an_empty_gallery_says_how_to_take_screenshots(qtbot, monkeypatch, tmp_path):
    monkeypatch.setattr(screenshots, "cfg", Config(screenshot_folder=str(tmp_path), screenshot_hotkey_enable=True,
                                                   hotkey_screenshot="f12"))
    window = QWidget()
    qtbot.addWidget(window)
    dialog = screenshots.GalleryDialog(window)
    assert dialog.list.count() == 0 and "F12" in dialog.emptyLabel.text()
    dialog.reject()


def test_the_hotkey_only_captures_while_the_game_runs(qtbot, monkeypatch, tmp_path):
    monkeypatch.setattr(screenshots, "cfg", Config(screenshot_folder=str(tmp_path)))
    captured = []
    monkeypatch.setattr(screenshots.screenshot, "capture", lambda target: captured.append(target) or (None, "no_game"))
    window = QWidget()
    qtbot.addWidget(window)
    monitor = SimpleNamespace(running=False)
    service = screenshots.ScreenshotHotkey(window, monitor)
    assert service._handle is None  # Turned off: no key registered.
    service.capture()
    assert captured == []
    monitor.running = True
    service.capture()
    qtbot.waitUntil(lambda: service._job is None, timeout=3000)
    assert captured == [str(tmp_path)]


def test_the_saved_notice_shows_the_picture_and_a_click_opens_the_gallery(qtbot, monkeypatch, tmp_path):
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QSystemTrayIcon

    class Tray(QSystemTrayIcon):  # Never shown: it only records the notices.
        def __init__(self):
            super().__init__()
            self.notices = []

        def isVisible(self):
            return True

        def showMessage(self, title, text, icon, msecs):
            self.notices.append((title, text, icon))

    picture = tmp_path / "shot.png"
    Image.new("RGB", (1920, 1080), "blue").save(picture)
    monkeypatch.setattr(screenshots, "cfg", Config(screenshot_folder=str(tmp_path)))
    monkeypatch.setattr(screenshots.screenshot, "capture", lambda target: (str(picture), ""))
    window = QWidget()
    qtbot.addWidget(window)
    window.tray_icon = Tray()
    service = screenshots.ScreenshotHotkey(window, SimpleNamespace(running=True))
    opened = []
    monkeypatch.setattr(service, "openGallery", lambda: opened.append(1))

    service.capture()
    qtbot.waitUntil(lambda: bool(window.tray_icon.notices), timeout=3000)
    title, text, icon = window.tray_icon.notices[-1]
    assert title == screenshots.tr("已保存截图") and "shot.png" in text
    assert isinstance(icon, QIcon) and not icon.isNull()  # The picture itself.

    window.tray_icon.messageClicked.emit()
    qtbot.waitUntil(lambda: opened == [1], timeout=1000)

    screenshots.show_tray_message(window.tray_icon, "Nanafey Assistant", "其他提示",
                                  QSystemTrayIcon.MessageIcon.Information, 2000)
    window.tray_icon.messageClicked.emit()  # Another feature's notice: not the gallery.
    qtbot.wait(50)
    assert opened == [1]
