import threading
from types import SimpleNamespace

from PySide6.QtWidgets import QWidget

from app.content import game_files as cards
from app.home_interface import LaunchPanel
from module.hna import game_files, servers
from module.hna.sophon.local import Expected
from module.hna.sophon.repair import RepairResult
from module.hna.sophon.update import PredownloadResult, UpdateResult
from module.hna.sophon.verify import Problem, VerifyResult

tr = cards.tr


def make_cards(qtbot, monkeypatch, folder="C:/Game"):
    monkeypatch.setattr(game_files, "game_folder", lambda config: folder)
    monkeypatch.setattr(game_files, "fetch_remote", lambda server, branch, **kw: "remote")
    window = QWidget()
    qtbot.addWidget(window)
    host = SimpleNamespace(card_parent=window, window=window)
    view = cards.GameFilesCards(host, cards.service_for(window))
    service = view.service
    monkeypatch.setattr(service, "confirm", lambda *args: True)
    bars = []
    for kind in ("success", "warning", "error"):
        monkeypatch.setattr(cards.InfoBar, kind,
                            lambda title, content="", _kind=kind, **kw: bars.append((_kind, title, content)))
    return view, service, bars


def wait(qtbot, service):
    qtbot.waitUntil(lambda: service.job is None, timeout=5000)


def status(installed="0.75.0", latest="0.75.0", pre=""):
    return game_files.Status("C:/Game", servers.CN, installed, latest, pre)


def test_without_a_game_the_cards_say_what_to_do(qtbot, monkeypatch):
    view, service, _ = make_cards(qtbot, monkeypatch, folder=None)
    assert view.updateCard.button.isEnabled() and not view.verifyCard.button.isEnabled()
    assert view.updateCard.button.text() == tr("安装游戏")
    assert view.updateCard.contentLabel.text() == tr("未找到游戏。可以从官方服务器下载安装，或在「运行方式」中设置游戏路径")
    assert service.check() is False


def test_check_then_update_runs_in_background_and_checks_again(qtbot, monkeypatch):
    view, service, bars = make_cards(qtbot, monkeypatch)
    checks = [(status("0.75.0", "0.76.0"), "main", None), (status("0.76.0", "0.76.0"), "main", None)]
    monkeypatch.setattr(game_files, "check", lambda config: checks.pop(0))
    view.updateClicked()
    wait(qtbot, service)
    assert view.updateCard.button.text() == tr("更新")
    assert view.updateCard.contentLabel.text() == tr("可从 {installed} 更新到 {latest}").format(
        installed="0.75.0", latest="0.76.0")

    threads = []

    def run_update(folder, remote, *, progress, cancelled, settings=None):
        threads.append(threading.current_thread())
        assert remote == "remote"
        progress(("download", 50, 100, 10))
        return UpdateResult(version="0.76.0")

    monkeypatch.setattr(game_files, "run_update", run_update)
    view.updateClicked()
    assert view.updateCard.button.text() == tr("暂停") and not view.verifyCard.button.isEnabled()
    qtbot.waitUntil(lambda: not checks, timeout=5000)
    wait(qtbot, service)
    assert threads and threads[0] is not threading.main_thread()
    assert bars[0][:2] == ("success", tr("游戏已更新到 {version}").format(version="0.76.0"))
    assert view.updateCard.contentLabel.text() == tr("已是最新版本 {version}").format(version="0.76.0")
    assert view.verifyCard.button.isEnabled()


def test_pausing_an_update_offers_to_continue(qtbot, monkeypatch):
    view, service, bars = make_cards(qtbot, monkeypatch)
    service.status, service.main = status("0.75.0", "0.76.0"), "main"
    started = threading.Event()

    def run_update(folder, remote, *, progress, cancelled, settings=None):
        started.set()
        while not cancelled():
            pass
        return UpdateResult(version="0.76.0", cancelled=True)

    monkeypatch.setattr(game_files, "run_update", run_update)
    view.updateClicked()
    assert started.wait(5)
    view.updateClicked()  # Pause
    wait(qtbot, service)
    assert view.updateCard.button.text() == tr("继续更新") and not bars


def test_busy_and_failed_updates_explain_themselves(qtbot, monkeypatch):
    view, service, bars = make_cards(qtbot, monkeypatch)
    service.status, service.main = status("0.75.0", "0.76.0"), "main"

    def busy(*args, **kwargs):
        raise game_files.Busy("game_running")

    monkeypatch.setattr(game_files, "run_update", busy)
    view.updateClicked()
    wait(qtbot, service)
    assert bars[-1] == ("error", tr("更新未完成"), tr("游戏正在运行，请先关闭游戏"))

    monkeypatch.setattr(game_files, "run_update", lambda *a, **k: UpdateResult(error="no_space"))
    view.updateClicked()
    wait(qtbot, service)
    assert bars[-1][2].startswith(tr("游戏所在的磁盘空间不足"))
    assert view.updateCard.button.isEnabled()


def test_quiet_checks_stay_quiet(qtbot, monkeypatch):
    view, service, bars = make_cards(qtbot, monkeypatch)

    def offline(config):
        raise game_files.api.SophonError("offline")

    monkeypatch.setattr(game_files, "check", offline)
    service.check(quiet=True)
    wait(qtbot, service)
    assert not bars
    service.check()
    wait(qtbot, service)
    assert bars[-1][:2] == ("error", tr("检查更新失败"))


def test_verify_finds_problems_and_repair_fixes_them(qtbot, monkeypatch):
    view, service, bars = make_cards(qtbot, monkeypatch)
    expected = Expected("GameAssembly.dll", "m", 2 * 1024 * 1024, "base")
    monkeypatch.setattr(game_files, "check", lambda config: (status(), "main", None))
    monkeypatch.setattr(game_files, "run_verify", lambda folder, remote, **kw: VerifyResult(
        checked=1, total=1, full=True, problems=[Problem("GameAssembly.dll", "content", expected)]))
    view.verifyClicked()
    wait(qtbot, service)
    assert view.verifyCard.button.text() == tr("修复")
    assert bars[-1][:2] == ("warning", tr("发现 {count} 个文件缺失或损坏").format(count=1))

    def run_repair(folder, problems, remote, *, progress, cancelled, settings=None):
        assert remote == "remote"
        progress(1, 2)
        return RepairResult(repaired=[p.path for p in problems])

    monkeypatch.setattr(game_files, "run_repair", run_repair)
    view.verifyClicked()
    wait(qtbot, service)
    assert not service.problems and view.verifyCard.button.text() == tr("校验")
    assert view.verifyCard.contentLabel.text() == tr("已修复 {count} 个文件").format(count=1)
    assert bars[-1][:2] == ("success", tr("已修复 {count} 个文件").format(count=1))


def test_verify_asks_for_an_update_first(qtbot, monkeypatch):
    view, service, bars = make_cards(qtbot, monkeypatch)
    monkeypatch.setattr(game_files, "check", lambda config: (status("0.75.0", "0.76.0"), "main", None))
    called = []
    monkeypatch.setattr(game_files, "run_verify", lambda *a, **k: called.append(1))
    view.verifyClicked()
    wait(qtbot, service)
    assert not called and bars[-1][:2] == ("warning", tr("请先更新游戏"))
    assert view.updateCard.button.text() == tr("更新")


def test_home_panel_turns_start_into_update_and_shows_progress(qtbot, monkeypatch):
    view, service, _ = make_cards(qtbot, monkeypatch)
    panel = LaunchPanel()
    qtbot.addWidget(panel)
    service.changed.connect(lambda: panel.showFiles(service))
    panel.showFiles(service)
    assert panel.startButton.text() == tr("开始游戏") and not panel.predownloadButton.isVisibleTo(panel)

    service.status, service.main, service.pre = status("0.75.0", "0.75.0", "0.76.0"), "main", "pre"
    service.changed.emit()
    assert panel.predownloadButton.isVisibleTo(panel) and panel.startButton.text() == tr("开始游戏")

    service.status = status("0.75.0", "0.76.0")
    service.changed.emit()
    assert panel.startButton.text() == tr("更新游戏") and not panel.predownloadButton.isVisibleTo(panel)

    release = threading.Event()

    def run_update(folder, remote, *, progress, cancelled, settings=None):
        progress(("download", 25, 100, 5))
        release.wait(5)
        return UpdateResult(version="0.76.0", cancelled=True)

    monkeypatch.setattr(game_files, "run_update", run_update)
    service.update()
    qtbot.waitUntil(lambda: service.fraction == 0.25, timeout=5000)
    assert panel.progressRow.isVisibleTo(panel) and panel.progressBar.value() == 250
    assert panel.startButton.text() == tr("暂停")
    release.set()
    wait(qtbot, service)
    assert not panel.progressRow.isVisibleTo(panel) and panel.startButton.text() == tr("继续更新")


def test_home_panel_pre_download_button(qtbot, monkeypatch):
    view, service, _ = make_cards(qtbot, monkeypatch)
    panel = LaunchPanel()
    qtbot.addWidget(panel)
    service.changed.connect(lambda: panel.showFiles(service))
    service.status, service.main, service.pre = status("0.75.0", "0.75.0", "0.76.0"), "main", "pre"
    calls = []
    monkeypatch.setattr(game_files, "run_predownload",
                        lambda folder, server, pre, remote, **kw: calls.append((pre, remote)) or PredownloadResult())
    service.predownload()
    wait(qtbot, service)
    assert calls == [("pre", "remote")]
    assert view.updateCard.contentLabel.text() == tr("{version} 已预下载完成，正式更新时只需替换文件").format(
        version="0.76.0")


def test_writing_jobs_block_starting_the_game(qtbot, monkeypatch):
    view, service, _ = make_cards(qtbot, monkeypatch)
    panel = LaunchPanel()
    qtbot.addWidget(panel)
    service.problems = [Problem("a", "missing", Expected("a", "m", 1, "base"))]
    service.status, service.remote = status(), "remote"
    release = threading.Event()
    monkeypatch.setattr(game_files, "run_repair", lambda *a, **k: release.wait(5) and RepairResult())
    service.repair()
    panel.showFiles(service)
    assert service.writing and not panel.startButton.isEnabled()
    release.set()
    wait(qtbot, service)
    panel.showFiles(service)
    assert panel.startButton.isEnabled()


def test_installing_the_game_sets_the_game_path_and_can_be_paused_and_continued(qtbot, monkeypatch, tmp_path):
    from module.hna import GAME_EXE
    view, service, bars = make_cards(qtbot, monkeypatch, folder=None)
    saved = {}
    monkeypatch.setattr(cards.cfg, "set_value", lambda key, value: saved.__setitem__(key, value))
    monkeypatch.setattr(cards.cfg, "get_value", lambda key, default=None: saved.get(key, default))
    monkeypatch.setattr(game_files, "latest_remote", lambda config: "remote")
    folder = str(tmp_path / "Nexus Anima")
    runs = []

    def run_install(path, remote, *, settings, progress, cancelled):
        runs.append(path)
        progress(50, 100)
        if len(runs) == 1:
            (tmp_path / "Nexus Anima").mkdir()
            (tmp_path / "Nexus Anima" / game_files.INSTALL_MARKER).write_text("1")
            return game_files.InstallResult(version="0.75.0", failed={}, cancelled=True)
        return game_files.InstallResult(version="0.75.0", failed={})

    monkeypatch.setattr(game_files, "run_install", run_install)
    service.install(folder)
    assert saved[cards.PENDING_INSTALL] == folder and view.updateCard.button.text() == tr("暂停")
    wait(qtbot, service)
    assert service.paused and service.pending_install() == folder, bars
    assert view.updateCard.button.text() == tr("继续安装")
    service.startInstall()  # Paused: continues without asking where again.
    wait(qtbot, service)
    assert runs == [folder, folder]
    assert saved["game_path"] == __import__("os").path.join(folder, GAME_EXE)
    assert saved[cards.PENDING_INSTALL] == "" and bars[-1][:2] == ("success", tr("游戏已安装"))


def test_the_install_dialog_explains_each_kind_of_folder(qtbot, tmp_path):
    from app.content.install_dialog import InstallDialog
    from module.hna import GAME_EXE
    window = QWidget()
    window.resize(900, 700)
    qtbot.addWidget(window)
    dialog = InstallDialog(window, str(tmp_path / "new"))
    assert dialog.state == "new" and dialog.yesButton.isEnabled() and dialog.yesButton.text() == tr("开始安装")
    (tmp_path / "busy").mkdir()
    (tmp_path / "busy" / "photo.jpg").write_bytes(b"x")
    dialog.pathEdit.setText(str(tmp_path / "busy"))
    assert dialog.state == "not_empty" and not dialog.yesButton.isEnabled()
    (tmp_path / "game").mkdir()
    (tmp_path / "game" / GAME_EXE).write_bytes(b"x")
    dialog.pathEdit.setText(str(tmp_path / "game"))
    assert dialog.state == "installed" and dialog.yesButton.text() == tr("使用")
    dialog.pathEdit.setText("relative\path")
    assert dialog.state == "invalid" and not dialog.validate()
    dialog.reject()


def test_home_offers_the_install_when_there_is_no_game(qtbot, monkeypatch):
    view, service, _ = make_cards(qtbot, monkeypatch, folder=None)
    panel = LaunchPanel()
    qtbot.addWidget(panel)
    panel.showFiles(service)
    assert panel.mode == "install" and panel.startButton.text() == tr("安装游戏") and panel.startButton.isEnabled()
