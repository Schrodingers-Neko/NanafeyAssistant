import threading
from types import SimpleNamespace

from PySide6.QtWidgets import QWidget

from app.content import game_files as cards
from module.hna import game_files, servers
from module.hna.sophon.local import Expected
from module.hna.sophon.repair import RepairResult
from module.hna.sophon.update import UpdateResult
from module.hna.sophon.verify import Problem, VerifyResult

tr = cards.tr


def make_controller(qtbot, monkeypatch, folder="C:/Game"):
    monkeypatch.setattr(game_files, "game_folder", lambda config: folder)
    parent = QWidget()
    qtbot.addWidget(parent)
    controller = cards.GameFilesController(SimpleNamespace(card_parent=parent, window=parent))
    monkeypatch.setattr(controller, "confirm", lambda *args: True)
    bars = []
    for kind in ("success", "warning", "error"):
        monkeypatch.setattr(cards.InfoBar, kind, lambda title, content="", _kind=kind, **kw: bars.append((_kind, title, content)))
    return controller, bars


def wait(qtbot, controller):
    qtbot.waitUntil(lambda: controller.job is None, timeout=5000)


def status(installed="0.75.0", latest="0.75.0", pre=""):
    return game_files.Status("C:/Game", servers.CN, installed, latest, pre)


def test_without_a_game_the_cards_say_what_to_do(qtbot, monkeypatch):
    controller, _ = make_controller(qtbot, monkeypatch, folder=None)
    assert not controller.updateCard.button.isEnabled() and not controller.verifyCard.button.isEnabled()
    assert controller.updateCard.contentLabel.text() == tr("未找到游戏，请先在「运行方式」中设置游戏路径")


def test_check_then_update_runs_in_background_and_checks_again(qtbot, monkeypatch):
    controller, bars = make_controller(qtbot, monkeypatch)
    checks = [(status("0.75.0", "0.76.0"), "remote", None), (status("0.76.0", "0.76.0"), "remote", None)]
    monkeypatch.setattr(game_files, "check", lambda config: checks.pop(0))
    controller.updateClicked()
    wait(qtbot, controller)
    assert controller.updateCard.button.text() == tr("更新")
    assert controller.updateCard.contentLabel.text() == tr("可从 {installed} 更新到 {latest}").format(
        installed="0.75.0", latest="0.76.0")

    threads = []

    def run_update(folder, remote, *, progress, cancelled):
        threads.append(threading.current_thread())
        progress(("download", 50, 100, 10))
        return UpdateResult(version="0.76.0")

    monkeypatch.setattr(game_files, "run_update", run_update)
    controller.updateClicked()
    assert controller.updateCard.button.text() == tr("暂停") and not controller.verifyCard.button.isEnabled()
    qtbot.waitUntil(lambda: not checks, timeout=5000)
    wait(qtbot, controller)
    assert threads and threads[0] is not threading.main_thread()
    assert bars[0][:2] == ("success", tr("游戏已更新到 {version}").format(version="0.76.0"))
    assert controller.updateCard.contentLabel.text() == tr("已是最新版本 {version}").format(version="0.76.0")
    assert controller.verifyCard.button.isEnabled()


def test_pausing_an_update_offers_to_continue(qtbot, monkeypatch):
    controller, bars = make_controller(qtbot, monkeypatch)
    controller.status, controller.remote = status("0.75.0", "0.76.0"), "remote"
    started = threading.Event()

    def run_update(folder, remote, *, progress, cancelled):
        started.set()
        while not cancelled():
            pass
        return UpdateResult(version="0.76.0", cancelled=True)

    monkeypatch.setattr(game_files, "run_update", run_update)
    controller.updateClicked()
    assert started.wait(5)
    controller.updateClicked()  # Pause
    wait(qtbot, controller)
    assert controller.updateCard.button.text() == tr("继续更新") and not bars


def test_busy_and_failed_updates_explain_themselves(qtbot, monkeypatch):
    controller, bars = make_controller(qtbot, monkeypatch)
    controller.status, controller.remote = status("0.75.0", "0.76.0"), "remote"

    def busy(*args, **kwargs):
        raise game_files.Busy("game_running")

    monkeypatch.setattr(game_files, "run_update", busy)
    controller.updateClicked()
    wait(qtbot, controller)
    assert bars[-1] == ("error", tr("更新未完成"), tr("游戏正在运行，请先关闭游戏"))

    monkeypatch.setattr(game_files, "run_update", lambda *a, **k: UpdateResult(error="no_space"))
    controller.updateClicked()
    wait(qtbot, controller)
    assert bars[-1][2].startswith(tr("游戏所在的磁盘空间不足"))
    assert controller.updateCard.button.isEnabled()


def test_verify_finds_problems_and_repair_fixes_them(qtbot, monkeypatch):
    controller, bars = make_controller(qtbot, monkeypatch)
    expected = Expected("GameAssembly.dll", "m", 2 * 1024 * 1024, "base")
    monkeypatch.setattr(game_files, "check", lambda config: (status(), "remote", None))
    monkeypatch.setattr(game_files, "run_verify", lambda folder, remote, **kw: VerifyResult(
        checked=1, total=1, full=True, problems=[Problem("GameAssembly.dll", "content", expected)]))
    controller.verifyClicked()
    wait(qtbot, controller)
    assert controller.verifyCard.button.text() == tr("修复")
    assert bars[-1][:2] == ("warning", tr("发现 {count} 个文件缺失或损坏").format(count=1))

    def run_repair(folder, problems, remote, *, progress, cancelled):
        progress(1, 2)
        return RepairResult(repaired=[p.path for p in problems])

    monkeypatch.setattr(game_files, "run_repair", run_repair)
    controller.verifyClicked()
    wait(qtbot, controller)
    assert not controller.problems and controller.verifyCard.button.text() == tr("校验")
    assert bars[-1][:2] == ("success", tr("已修复 {count} 个文件").format(count=1))


def test_verify_asks_for_an_update_first(qtbot, monkeypatch):
    controller, bars = make_controller(qtbot, monkeypatch)
    monkeypatch.setattr(game_files, "check", lambda config: (status("0.75.0", "0.76.0"), "remote", None))
    called = []
    monkeypatch.setattr(game_files, "run_verify", lambda *a, **k: called.append(1))
    controller.verifyClicked()
    wait(qtbot, controller)
    assert not called and bars[-1][:2] == ("warning", tr("请先更新游戏"))
    assert controller.updateCard.button.text() == tr("更新")
