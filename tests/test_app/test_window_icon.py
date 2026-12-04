"""The taskbar ID must change whenever a value Windows copies into its saved shortcut changes.

Explorer keeps an ImplicitAppShortcuts .lnk per taskbar ID with the relaunch command, name and icon
path it first saw. Renaming March7th.ico to Nanafey.ico kept the same bytes, so the ID stayed the
same, the saved shortcut pointed at a missing file and the taskbar showed a blank page.
"""
from app.common.window_icon import _visual_hash


def _ids(tmp_path, *names):
    data = b"\0\0\1\0icon bytes"
    result = []
    for name in names:
        icon = tmp_path / name
        icon.write_bytes(data)
        result.append(_visual_hash(icon, f"{icon},0", "pythonw.exe app.py", "Nanafey Assistant"))
    return result


def test_renaming_the_icon_file_gives_a_new_id(tmp_path):
    old, new = _ids(tmp_path, "March7th.ico", "Nanafey.ico")
    assert old != new


def test_the_same_setup_keeps_its_id(tmp_path):
    icon = tmp_path / "Nanafey.ico"
    icon.write_bytes(b"icon")
    first = _visual_hash(icon, f"{icon},0", "a.exe", "Nanafey Assistant")
    assert first == _visual_hash(icon, f"{icon},0", "a.exe", "Nanafey Assistant")


def test_a_new_relaunch_command_or_name_gives_a_new_id(tmp_path):
    icon = tmp_path / "Nanafey.ico"
    icon.write_bytes(b"icon")
    base = _visual_hash(icon, f"{icon},0", "a.exe", "Nanafey Assistant")
    assert base != _visual_hash(icon, f"{icon},0", "b.exe", "Nanafey Assistant")
    assert base != _visual_hash(icon, f"{icon},0", "a.exe", "Nanafey Launcher")


def test_new_icon_artwork_gives_a_new_id(tmp_path):
    icon = tmp_path / "Nanafey.ico"
    icon.write_bytes(b"old art")
    before = _visual_hash(icon, f"{icon},0", "a.exe", "Nanafey Assistant")
    icon.write_bytes(b"new art")
    assert before != _visual_hash(icon, f"{icon},0", "a.exe", "Nanafey Assistant")
