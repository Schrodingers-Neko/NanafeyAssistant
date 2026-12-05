# coding:utf-8
"""「桌面快捷方式」对话框：按选择生成快捷方式、名称自动填写、替换前确认、失败时留在对话框里说明。

快捷方式只写到 tmp_path，从不碰真实桌面。
"""
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="桌面快捷方式只在 Windows 上提供")


@pytest.fixture()
def settings(monkeypatch):
    values = {"after_finish": "None"}

    class FakeCfg:
        def get_value(self, key, default=None):
            return values.get(key, default)

    monkeypatch.setattr("app.card.desktop_shortcut_setting_card.cfg", FakeCfg())
    monkeypatch.setattr("app.card.desktop_shortcut_setting_card.display_connection", lambda config: {})
    monkeypatch.setattr("app.card.desktop_shortcut_setting_card.supported_tasks",
                        lambda connection: {"main": "完整运行", "routine": "每日实训", "game": "启动游戏",
                                            "notify": "测试消息推送"})
    return values


@pytest.fixture()
def build(qtbot, tmp_path, monkeypatch, settings):
    from utils import paths
    install = tmp_path / "install"
    install.mkdir()
    monkeypatch.setattr(paths, "layout", lambda: paths.Layout(install, install, "portable"))
    desktop = tmp_path / "Desktop"
    desktop.mkdir()

    def make():
        from PySide6.QtWidgets import QWidget
        from app.card.desktop_shortcut_setting_card import DesktopShortcutDialog
        parent = QWidget()
        parent.resize(960, 640)
        qtbot.addWidget(parent)
        dialog = DesktopShortcutDialog(parent, folder=desktop)
        dialog._parent = parent  # 保持引用，避免父窗口被回收
        return dialog
    make.desktop = desktop
    return make


def select(combo, data):
    combo.setCurrentIndex(combo.findData(data))


def test_task_list_leaves_out_game_and_notify(build):
    dialog = build()
    tasks = [dialog.taskCombo.itemData(i) for i in range(dialog.taskCombo.count())]
    assert tasks == ["main", "routine"]


def test_launcher_shortcut_is_the_default(build):
    dialog = build()
    assert not dialog.taskCombo.isVisibleTo(dialog) and not dialog.exitCheck.isVisibleTo(dialog)
    assert dialog.nameEdit.text() == "Nanafey Assistant"
    assert dialog.validate()
    assert dialog.created == build.desktop / "Nanafey Assistant.lnk" and dialog.created.exists()


def test_task_shortcut_with_exit(build):
    from utils import shortcuts
    dialog = build()
    select(dialog.kindCombo, shortcuts.TASK)
    select(dialog.taskCombo, "routine")
    assert dialog.taskCombo.isVisibleTo(dialog) and dialog.exitCheck.isVisibleTo(dialog)
    assert dialog.nameEdit.text() == shortcuts.default_name(shortcuts.TASK, "routine")
    dialog.exitCheck.setChecked(True)
    assert dialog.shortcut().arguments[-2:] == ("routine", "-e")
    assert dialog.validate()
    assert shortcuts.read(dialog.created)["arguments"].endswith("routine -e")


def test_game_shortcut_uses_start_game(build):
    from utils import shortcuts
    dialog = build()
    select(dialog.kindCombo, shortcuts.GAME)
    assert dialog.shortcut().arguments[-1] == shortcuts.START_GAME_ARG
    assert dialog.nameEdit.text() == "Nanafey · 启动游戏"


def test_typed_name_is_kept_when_the_choice_changes(build):
    from utils import shortcuts
    dialog = build()
    dialog.nameEdit.setText("我的小助手")
    dialog.nameEdit.textEdited.emit("我的小助手")
    select(dialog.kindCombo, shortcuts.GAME)
    assert dialog.nameEdit.text() == "我的小助手"
    dialog.nameEdit.setText("")
    dialog.nameEdit.textEdited.emit("")  # 清空名称后恢复自动填写
    select(dialog.kindCombo, shortcuts.LAUNCHER)
    assert dialog.nameEdit.text() == "Nanafey Assistant"


def test_after_run_action_is_mentioned_for_task_shortcuts(build, settings):
    from utils import shortcuts
    settings["after_finish"] = "Shutdown"
    dialog = build()
    assert not dialog.afterRunLabel.isVisibleTo(dialog)
    select(dialog.kindCombo, shortcuts.TASK)
    assert dialog.afterRunLabel.isVisibleTo(dialog) and "关机" in dialog.afterRunLabel.text()


def test_existing_shortcut_is_replaced_only_after_confirming(build, monkeypatch):
    from app.card.desktop_shortcut_setting_card import DesktopShortcutDialog
    existing = build.desktop / "Nanafey Assistant.lnk"
    existing.write_bytes(b"old")
    answers = []
    monkeypatch.setattr(DesktopShortcutDialog, "_confirmReplace", lambda self, name: answers.pop(0))
    dialog = build()
    answers.append(False)
    assert not dialog.validate() and dialog.created is None
    assert existing.read_bytes() == b"old"
    answers.append(True)
    assert dialog.validate() and existing.read_bytes() != b"old"


def test_write_failure_stays_in_the_dialog(build, monkeypatch):
    from utils import shortcuts

    def fail(*args, **kwargs):
        raise OSError("拒绝访问")
    monkeypatch.setattr(shortcuts, "write", fail)
    dialog = build()
    assert not dialog.validate()
    assert dialog.errorLabel.isVisibleTo(dialog) and "拒绝访问" in dialog.errorLabel.text()
    select(dialog.kindCombo, shortcuts.GAME)
    assert not dialog.errorLabel.isVisibleTo(dialog)


def test_card_is_registered_for_search_on_windows():
    from module.search.setting_text import DESCRIPTIONS
    from module.settings_registry import SETTINGS
    assert "desktopShortcutCard" in DESCRIPTIONS
    assert any(getattr(item, "id", None) == "desktopShortcutCard" for item in SETTINGS)
