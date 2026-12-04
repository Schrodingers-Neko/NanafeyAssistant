from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QWidget

from app.content import game_files as files_view
from app.content import game_monitor
from app.home_interface import LaunchPanel
from module.hna import attach, process

tr = game_monitor.tr


@pytest.fixture
def setup(qtbot, monkeypatch, tmp_path):
    values = {"hnaunlocker_enable": True, "hnaunlocker_risk_accepted": True, "hnaunlocker_auto_attach": True,
              "start_game_timeout": 10}
    # A stand-in config: these tests must never write the real one.
    monkeypatch.setattr(game_monitor, "cfg", SimpleNamespace(get_value=lambda key, default=None: values.get(key, default),
                                                             set_value=values.__setitem__))
    import app.home_interface as home
    monkeypatch.setattr(home, "unlocker_setup_state", lambda config=None: ("", ""))  # Not this PC's install.
    # A game is set up, and not this PC's own (a CI runner has none, and the button would offer 安装游戏).
    from module.hna import game_files
    monkeypatch.setattr(game_files, "game_folder", lambda config: str(tmp_path))
    window = QWidget()
    qtbot.addWidget(window)
    scans = {"now": process.Scan(None, False)}
    monitor = game_monitor.GameMonitor(window, interval=60_000, scan=lambda: scans["now"])
    service = files_view.service_for(window)
    panel = LaunchPanel()
    qtbot.addWidget(panel)
    monitor.changed.connect(lambda: panel.showFiles(service, monitor))
    panel.showFiles(service, monitor)
    bars = []
    for kind in ("success", "warning", "error", "info"):
        monkeypatch.setattr(game_monitor.InfoBar, kind,
                            lambda title, content="", _kind=kind, **kw: bars.append((_kind, title)))
    return SimpleNamespace(monitor=monitor, panel=panel, scans=scans, values=values, bars=bars, window=window)


def wait_idle(qtbot, monitor):
    qtbot.waitUntil(lambda: not monitor.attaching and not monitor.ending and not monitor.stopping, timeout=5000)


def test_button_follows_launch_running_and_end(qtbot, setup, monkeypatch):
    monitor, panel, scans = setup.monitor, setup.panel, setup.scans
    assert panel.mode == "start" and panel.startButton.text() == tr("开始游戏")

    monitor.begin_launch(controller=None)
    assert panel.mode == "launching" and not panel.startButton.isEnabled()
    assert panel.cancelButton.isVisibleTo(panel)

    setup.values["hnaunlocker_auto_attach"] = False
    scans["now"] = process.Scan(7, True)  # The game appeared, with HNAUnlocker.
    monitor.poll()
    assert not monitor.launching and panel.mode == "end" and panel.startButton.text() == tr("结束游戏")
    assert not panel.cancelButton.isVisibleTo(panel) and panel.chipMode == "options"

    ended = []
    monkeypatch.setattr(process, "close_game", lambda: ended.append(1) or "closed")
    monitor.end_game()
    assert panel.mode == "ending"
    scans["now"] = process.Scan(None, False)
    wait_idle(qtbot, monitor)
    assert ended == [1] and panel.mode == "start"


def test_a_game_opened_elsewhere_is_seen_and_hnaunlocker_offered(qtbot, setup, monkeypatch):
    monitor, panel = setup.monitor, setup.panel
    setup.values["hnaunlocker_auto_attach"] = False
    setup.scans["now"] = process.Scan(9, False)  # Opened by the official launcher, no HNAUnlocker.
    monitor.poll()
    assert panel.mode == "end" and panel.chipMode == "attach"
    assert panel.unlockerButton.text() == tr("HNAUnlocker 未应用 · 点击应用")

    calls = []
    monkeypatch.setattr(attach, "attach", lambda config, pid: calls.append(pid) or attach.AttachResult("applied", "60"))
    monitor.attach()
    assert panel.chipMode == "attaching"
    setup.scans["now"] = process.Scan(9, True)
    wait_idle(qtbot, monitor)
    assert calls == [9] and panel.chipMode == "options"
    assert setup.bars[-1] == ("success", tr("HNAUnlocker 已应用到游戏"))


def test_auto_attach_runs_once_per_game_process(qtbot, setup, monkeypatch):
    monitor = setup.monitor
    monkeypatch.setattr(attach, "ENABLED", True)
    monkeypatch.setattr(attach, "handled", lambda pid, status=None: False)
    calls = []
    monkeypatch.setattr(attach, "attach", lambda config, pid: calls.append(pid) or attach.AttachResult("failed", "denied"))
    setup.scans["now"] = process.Scan(5, False)
    monitor.poll()
    wait_idle(qtbot, monitor)
    monitor.poll()
    wait_idle(qtbot, monitor)
    assert calls == [5]  # Failed once: not retried automatically for this game process.
    assert setup.bars[-1] == ("warning", tr("HNAUnlocker 未能应用到游戏"))
    setup.scans["now"] = process.Scan(6, False)  # The game was restarted.
    monitor.poll()
    wait_idle(qtbot, monitor)
    assert calls == [5, 6]


def test_cancel_launch_stops_hnaunlocker_and_the_game(qtbot, setup, monkeypatch):
    monitor, panel = setup.monitor, setup.panel
    stopped = []
    session_process = SimpleNamespace(poll=lambda: None, terminate=lambda: stopped.append("hnaunlocker"))
    controller = SimpleNamespace(unlocker_session=SimpleNamespace(process=session_process))
    monkeypatch.setattr(process, "close_game", lambda wait=None: stopped.append("game") or "ended")
    monitor.begin_launch(controller)
    monitor.cancel_launch()
    assert panel.mode == "ending"
    wait_idle(qtbot, monitor)
    assert stopped == ["hnaunlocker", "game"] and panel.mode == "start"


def test_a_launch_that_never_shows_up_times_out(setup, monkeypatch):
    monitor = setup.monitor
    monitor.begin_launch(None)
    monitor.launch_started -= 11 * 60
    monitor.poll()
    assert not monitor.launching and setup.bars[-1] == ("warning", tr("游戏没有出现"))


def test_home_label_offers_hnaunlocker_install_and_update(setup, monkeypatch):
    import app.home_interface as home
    panel = setup.panel
    monkeypatch.setattr(home, "unlocker_summary", lambda config=None: "HNAUnlocker · 60 FPS")
    monkeypatch.setattr(home, "unlocker_setup_state", lambda config=None: ("update", "0.5.0"))
    panel.refresh()
    assert panel.chipMode == "setup"
    assert panel.unlockerButton.text() == "HNAUnlocker · 60 FPS · " + tr("可更新到 {version}").format(version="0.5.0")
    monkeypatch.setattr(home, "unlocker_setup_state", lambda config=None: ("install", "0.5.0"))
    panel.refresh()
    assert panel.chipMode == "setup" and panel.unlockerButton.text() == tr("HNAUnlocker 未安装 · 点击安装")
    monkeypatch.setattr(home, "unlocker_setup_state", lambda config=None: ("", ""))
    panel.refresh()
    assert panel.chipMode == "options" and panel.unlockerButton.text() == "HNAUnlocker · 60 FPS"


def test_setup_state_follows_the_pinned_release(monkeypatch):
    import app.home_interface as home
    from module.hna import setup
    config = SimpleNamespace(get_value=lambda key, default=None: {"hnaunlocker_enable": True}.get(key, default))
    monkeypatch.setattr(setup, "status", lambda config: setup.Status(None, None))
    assert home.unlocker_setup_state(config) == ("install", setup.RELEASE.label)
    monkeypatch.setattr(setup, "status", lambda config: setup.Status("x.exe", (0, 4, 0)))
    assert home.unlocker_setup_state(config) == ("update", setup.RELEASE.label)
    monkeypatch.setattr(setup, "status", lambda config: setup.Status("x.exe", setup.RELEASE.version))
    assert home.unlocker_setup_state(config) == ("", "")
    off = SimpleNamespace(get_value=lambda key, default=None: False)
    assert home.unlocker_setup_state(off) == ("", "")  # No update offered while it's off...
    monkeypatch.setattr(setup, "status", lambda config: setup.Status(None, None))
    assert home.unlocker_setup_state(off) == ("install", setup.RELEASE.label)  # ...but a missing one is.


def test_home_label_while_hnaunlocker_is_missing_or_being_installed(setup, monkeypatch):
    import app.home_interface as home
    from app.content import hna_setup
    panel = setup.panel
    setup.values["hnaunlocker_enable"] = False
    monkeypatch.setattr(home, "unlocker_setup_state", lambda config=None: ("install", "0.5.1"))
    setup.scans["now"] = process.Scan(9, False)
    setup.monitor.poll()
    # Uninstalled: switched on or off, the label leads to installing it, not to the switch or attaching.
    assert panel.chipMode == "setup" and panel.unlockerButton.text() == tr("HNAUnlocker 未安装 · 点击安装")
    setup.values["hnaunlocker_enable"] = True
    panel.refresh()
    assert panel.chipMode == "setup"

    monkeypatch.setattr(hna_setup, "_installing", [True])
    panel.refresh()
    assert panel.chipMode == "attaching" and not panel.unlockerButton.isEnabled()
    assert panel.unlockerButton.text() == tr("正在安装或卸载 HNAUnlocker…")


def test_nothing_attaches_while_hnaunlocker_is_being_installed(qtbot, setup, monkeypatch):
    from app.content import hna_setup
    monkeypatch.setattr(attach, "ENABLED", True)
    monkeypatch.setattr(attach, "handled", lambda pid, status=None: False)
    calls = []
    monkeypatch.setattr(attach, "attach", lambda config, pid: calls.append(pid) or attach.AttachResult("applied", "60"))
    monkeypatch.setattr(hna_setup, "_installing", [True])
    setup.scans["now"] = process.Scan(5, False)
    setup.monitor.poll()
    setup.monitor.attach()
    assert calls == [] and not setup.monitor.attaching
    hna_setup._installing[0] = False  # Done: the next look attaches as usual.
    setup.monitor.poll()
    wait_idle(qtbot, setup.monitor)
    assert calls == [5]


def test_companions_start_when_the_game_starts_and_close_when_it_exits(qtbot, setup, monkeypatch):
    from module.hna import companions
    calls = []
    item = companions.Companion("C:/Tools/tool.exe", close_with_game=True)
    monkeypatch.setattr(companions, "load", lambda config: (item,))
    monkeypatch.setattr(companions, "start", lambda listed: calls.append("start") or [companions.Started(item, 5)])
    monkeypatch.setattr(companions, "stop", lambda started: calls.append(("stop", [s.pid for s in started])) or [])
    monitor = setup.monitor
    monitor.poll()                                   # First look: nothing running.
    setup.scans["now"] = process.Scan(7, True)
    monitor.poll()                                   # The game started.
    qtbot.waitUntil(lambda: bool(monitor.companions), timeout=3000)
    setup.scans["now"] = process.Scan(None, False)
    monitor.poll()                                   # The game exited.
    qtbot.waitUntil(lambda: len(calls) == 2, timeout=3000)
    assert calls == ["start", ("stop", [5])] and monitor.companions == []


def test_a_game_already_running_when_nanafey_opens_starts_nothing(qtbot, monkeypatch):
    from module.hna import companions
    monkeypatch.setattr(game_monitor, "cfg", SimpleNamespace(get_value=lambda key, default=None: default))
    monkeypatch.setattr(companions, "load", lambda config: (companions.Companion("C:/x.exe"),))
    monkeypatch.setattr(companions, "start", lambda listed: pytest.fail("started for a game that was already open"))
    window = QWidget()
    qtbot.addWidget(window)
    monitor = game_monitor.GameMonitor(window, interval=60_000, scan=lambda: process.Scan(7, True))
    monitor.poll()
    monitor.poll()
    assert monitor.running and monitor.companions == []


# Stop HNAUnlocker from Home ---------------------------------------------------------------------------

@pytest.fixture
def stop_calls(monkeypatch):
    from module.hna import unlocker
    calls = []
    monkeypatch.setattr(attach, "ENABLED", True)
    monkeypatch.setattr(attach, "handled", lambda pid, status=None: False)
    monkeypatch.setattr(unlocker, "resolve_path", lambda config: "HNAUnlocker.exe")
    answers = {"next": ("stopped", 0)}
    monkeypatch.setattr(unlocker, "stop_session", lambda path: calls.append(path) or answers["next"])
    attaches = []
    monkeypatch.setattr(attach, "attach", lambda config, pid: attaches.append(pid) or attach.AttachResult("applied", ""))
    return SimpleNamespace(calls=calls, answers=answers, attaches=attaches)


def test_stop_button_shows_only_while_hnaunlocker_is_attached(setup):
    monitor, panel = setup.monitor, setup.panel
    setup.values["hnaunlocker_auto_attach"] = False
    assert not panel.stopUnlockerButton.isVisibleTo(panel)
    setup.scans["now"] = process.Scan(7, False)  # Game without HNAUnlocker: the label offers to apply it.
    monitor.poll()
    assert not panel.stopUnlockerButton.isVisibleTo(panel) and panel.chipMode == "attach"
    setup.scans["now"] = process.Scan(7, True)
    monitor.poll()
    assert panel.stopUnlockerButton.isVisibleTo(panel) and panel.stopUnlockerButton.isEnabled()
    monitor.begin_launch(None)  # Nothing to stop in the middle of a launch.
    assert not panel.stopUnlockerButton.isVisibleTo(panel)


def switch(setup, on):
    """Turn 启用 HNAUnlocker on or off, as the Settings page does."""
    setup.values["hnaunlocker_enable"] = on
    setup.monitor._config_changed(frozenset({"hnaunlocker_enable"}))


def test_stop_button_turns_hnaunlocker_off_and_restores_the_game(qtbot, setup, stop_calls):
    monitor, panel = setup.monitor, setup.panel
    setup.scans["now"] = process.Scan(7, True)
    monitor.poll()
    monitor.stop_unlocker()
    assert setup.values["hnaunlocker_enable"] is False  # The master switch goes off at once.
    assert panel.chipMode == "attaching" and panel.unlockerButton.text() == tr("正在停止 HNAUnlocker…")
    assert panel.stopUnlockerButton.isVisibleTo(panel) and not panel.stopUnlockerButton.isEnabled()
    setup.scans["now"] = process.Scan(7, False)  # HNAUnlocker restored the game and exited.
    wait_idle(qtbot, monitor)
    assert stop_calls.calls == ["HNAUnlocker.exe"]  # Asked once, although the switch's change came back.
    assert setup.bars[-1] == ("success", tr("已停止 HNAUnlocker"))
    # The label no longer applies it with one click: it opens the HNAUnlocker settings.
    assert panel.chipMode == "options" and panel.unlockerButton.text() == tr("HNAUnlocker 未启用 · 点击前往设置")
    assert not panel.stopUnlockerButton.isVisibleTo(panel)
    setup.scans["now"] = process.Scan(8, False)  # Off means off, also for the next game.
    monitor.poll()
    wait_idle(qtbot, monitor)
    assert stop_calls.attaches == [] and panel.chipMode == "options"


def test_turning_the_switch_off_in_settings_stops_a_running_hnaunlocker(qtbot, setup, stop_calls):
    setup.scans["now"] = process.Scan(7, True)
    setup.monitor.poll()
    switch(setup, False)
    setup.scans["now"] = process.Scan(7, False)
    wait_idle(qtbot, setup.monitor)
    assert stop_calls.calls == ["HNAUnlocker.exe"]
    assert setup.panel.unlockerButton.text() == tr("HNAUnlocker 未启用 · 点击前往设置")


def test_turning_the_switch_off_without_hnaunlocker_running_changes_only_the_label(qtbot, setup, stop_calls):
    setup.values["hnaunlocker_auto_attach"] = False
    setup.scans["now"] = process.Scan(7, False)
    setup.monitor.poll()
    switch(setup, False)
    wait_idle(qtbot, setup.monitor)
    assert stop_calls.calls == [] and setup.panel.unlockerButton.text() == tr("HNAUnlocker 未启用 · 点击前往设置")


def test_turning_it_back_on_offers_to_apply_but_does_not_attach_by_itself(qtbot, setup, stop_calls):
    monitor, panel = setup.monitor, setup.panel
    setup.scans["now"] = process.Scan(7, True)
    monitor.poll()
    monitor.stop_unlocker()
    setup.scans["now"] = process.Scan(7, False)
    wait_idle(qtbot, monitor)
    switch(setup, True)
    monitor.poll()
    wait_idle(qtbot, monitor)
    assert stop_calls.attaches == [] and panel.chipMode == "attach"
    assert panel.unlockerButton.text() == tr("HNAUnlocker 未应用 · 点击应用")
    setup.scans["now"] = process.Scan(8, False)  # A new game process is a fresh start.
    monitor.poll()
    wait_idle(qtbot, monitor)
    assert stop_calls.attaches == [8]


def test_a_failed_restore_is_reported_and_kept_visible(qtbot, setup, stop_calls):
    monitor = setup.monitor
    setup.scans["now"] = process.Scan(7, True)
    monitor.poll()
    stop_calls.answers["next"] = ("restore_failed", 5)
    monitor.stop_unlocker()
    setup.scans["now"] = process.Scan(7, False)
    wait_idle(qtbot, monitor)
    assert setup.bars[-1] == ("warning", tr("HNAUnlocker 已停止，但没能完全还原游戏"))


def test_a_stop_that_fails_leaves_hnaunlocker_offered_again(qtbot, setup, stop_calls):
    monitor, panel = setup.monitor, setup.panel
    setup.scans["now"] = process.Scan(7, True)
    monitor.poll()
    stop_calls.answers["next"] = ("timeout", None)
    monitor.stop_unlocker()
    wait_idle(qtbot, monitor)  # Still running: the button comes back.
    assert setup.bars[-1] == ("warning", tr("没能停止 HNAUnlocker"))
    assert panel.stopUnlockerButton.isVisibleTo(panel) and panel.stopUnlockerButton.isEnabled()


def test_stop_never_reaches_a_real_hnaunlocker_in_tests(qtbot, setup, monkeypatch):
    from module.hna import unlocker
    monkeypatch.setattr(unlocker, "stop_session", lambda path: pytest.fail("reached HNAUnlocker"))
    setup.scans["now"] = process.Scan(7, True)
    setup.monitor.poll()
    setup.monitor.stop_unlocker()
    wait_idle(qtbot, setup.monitor)
