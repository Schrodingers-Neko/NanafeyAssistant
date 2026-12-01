"""module.hna.screenshot without a game: fake windows and fake captures."""
import os

from PIL import Image

from module.hna import screenshot


def picture(color):
    return Image.new("RGB", (64, 36), color)


def test_no_game_window_saves_nothing(tmp_path):
    assert screenshot.capture(str(tmp_path), find=lambda: (0, "")) == (None, "no_game")
    assert not list(tmp_path.iterdir())


def test_a_black_capture_falls_back_to_the_screen(tmp_path):
    path, reason = screenshot.capture(str(tmp_path / "shots"), find=lambda: (5, "game"),
                                      grab=lambda hwnd: picture("black"), fallback=lambda hwnd: picture("red"),
                                      now=0)
    assert reason == "" and os.path.basename(path).startswith("NexusAnima_") and path.endswith(".png")
    assert Image.open(path).getpixel((1, 1)) == (255, 0, 0)
    again, _ = screenshot.capture(str(tmp_path / "shots"), find=lambda: (5, "game"),
                                  grab=lambda hwnd: picture("blue"), now=0)
    assert again != path and again.endswith("_2.png")  # Same second: a new name, nothing overwritten.


def test_nothing_usable_is_a_failure(tmp_path):
    result = screenshot.capture(str(tmp_path), find=lambda: (5, "game"), grab=lambda hwnd: picture("black"),
                                fallback=lambda hwnd: None)
    assert result == (None, "failed")


def test_images_are_listed_newest_first(tmp_path):
    for index, name in enumerate(("a.png", "b.jpg", "notes.txt", "c.webp")):
        (tmp_path / name).write_bytes(b"x")
        os.utime(tmp_path / name, (1000 + index, 1000 + index))
    assert [os.path.basename(p) for p in screenshot.images(str(tmp_path))] == ["c.webp", "b.jpg", "a.png"]
    assert screenshot.images(str(tmp_path / "missing")) == []


def test_the_folder_setting_needs_a_full_path(tmp_path):
    class Config(dict):
        def get_value(self, key, default=None):
            return self.get(key, default)
    assert screenshot.folder(Config(screenshot_folder=str(tmp_path))) == str(tmp_path)
    assert screenshot.folder(Config(screenshot_folder="relative")) == screenshot.default_folder()
