from types import SimpleNamespace
from unittest.mock import Mock

from module.hna import DEFAULT_GAME_PATH, discovery, unlocker

GAME = r"D:\Games\Nexus Anima\games\NexusAnima Game\NexusAnima.exe"
LAUNCHER_DIR = r"D:\Games\Nexus Anima"


def fake_registry(subkeys, strings):
    def read_subkeys(hive, view, path):
        return subkeys.get((hive, view, path), [])

    def read_string(hive, view, path, name):
        return strings.get((hive, view, path, name))

    return read_subkeys, read_string


def test_finds_hyp_install_and_default_path():
    hyp = r"Software\miHoYo\HYP"
    read_subkeys, read_string = fake_registry(
        {(discovery.HKCU, 64, hyp): ["1_1"]},
        {(discovery.HKCU, 64, hyp + r"\1_1\abc_cn", "GameInstallPath"): r"D:\Games\Nexus Anima\games\NexusAnima Game"},
    )
    existing = {GAME.lower(), DEFAULT_GAME_PATH.lower()}
    found = discovery.find_installed(read_subkeys, read_string, lambda p: p.lower() in existing, lambda _: None)
    assert found == sorted([DEFAULT_GAME_PATH, GAME], key=str.lower)


def test_uninstall_entry_follows_launcher_config():
    root = discovery.UNINSTALL_ROOT
    read_subkeys, read_string = fake_registry(
        {(discovery.HKLM, 64, root): ["NexusAnima", "Other"]},
        {(discovery.HKLM, 64, root + r"\NexusAnima", "DisplayName"): "崩坏：因缘精灵",
         (discovery.HKLM, 64, root + r"\NexusAnima", "InstallPath"): LAUNCHER_DIR,
         (discovery.HKLM, 64, root + r"\Other", "DisplayName"): "Something else",
         (discovery.HKLM, 64, root + r"\Other", "InstallPath"): r"D:\Other"},
    )
    lines = {LAUNCHER_DIR + r"\config.ini": ["[launcher]", r"game_install_path=D:\Games\Nexus Anima\games\NexusAnima Game"]}
    found = discovery.find_installed(read_subkeys, read_string, lambda p: p.lower() == GAME.lower(), lines.get)
    assert found == [GAME]


def test_rejects_unsafe_and_wrong_paths():
    assert discovery.local_path(r"\\server\share\NexusAnima.exe") is None
    assert discovery.local_path("relative\\NexusAnima.exe") is None
    assert discovery.local_path('"C:\\Games\\NexusAnima.exe"') == r"C:\Games\NexusAnima.exe"
    assert discovery.launcher_directory(["[launcher]", r"game_install_path=C:\A", r"game_install_path=C:\B"]) is None
    assert discovery.launcher_directory(["[other]", r"game_install_path=C:\A"]) is None


def test_registry_errors_are_ignored():
    def broken(*_):
        raise OSError("denied")

    assert discovery.find_installed(broken, broken, lambda _: False, broken) == []


def test_options_are_clamped_and_command_matches_unlocker_cli():
    config = SimpleNamespace(get_value=lambda key, default=None: {
        "hnaunlocker_fps": 9999, "hnaunlocker_fov": "-75", "hnaunlocker_anti_fade": False,
        "hnaunlocker_exit_with_game": True, "hnaunlocker_headless": False}.get(key, default))
    options = unlocker.UnlockerOptions.from_config(config)
    assert options == unlocker.UnlockerOptions(fps=240, fov=-60.0, anti_fade=False, exit_with_game=True)
    assert unlocker.build_command("HNAUnlocker.exe", GAME, options, ("-popupwindow",)) == [
        "HNAUnlocker.exe", "--launch", "--game", GAME, "--fps", "240", "--fov", "-60",
        "--anti-fade", "off", "--exit-with-game", "on", "--minimized", "--", "-popupwindow"]


def test_launch_is_detached_and_runs_from_unlocker_folder(tmp_path):
    exe = tmp_path / "HNAUnlocker.exe"
    popen = Mock()
    unlocker.launch(str(exe), GAME, unlocker.UnlockerOptions(120, 0.0, True, True), popen=popen)
    args, kwargs = popen.call_args
    assert args[0][:4] == [str(exe), "--launch", "--game", GAME]
    assert kwargs["cwd"] == str(tmp_path)


def test_only_the_installed_copy_is_used(tmp_path, monkeypatch):
    """HNAUnlocker always runs as administrator, so only the copy its installer put in place counts; an
    old `hnaunlocker_path` left in a config changes nothing."""
    installed = tmp_path / "installed" / "HNAUnlocker.exe"
    other = tmp_path / "custom" / "HNAUnlocker.exe"
    for exe in (installed, other):
        exe.parent.mkdir()
        exe.write_bytes(b"x")
    monkeypatch.setattr(unlocker, "registered_path", lambda: None)
    monkeypatch.setattr(unlocker, "INSTALLED_PATH", str(installed))
    config = SimpleNamespace(get_value=lambda key, default=None: str(other) if key == "hnaunlocker_path" else default)
    assert unlocker.resolve_path(config) == str(installed)
    installed.unlink()
    assert unlocker.resolve_path(config) is None


def test_old_unlocker_without_command_line_is_detected():
    assert unlocker.supports_command_line("x", version_of=lambda _: (0, 2, 0)) is False
    assert unlocker.supports_command_line("x", version_of=lambda _: (0, 3, 0)) is True
    assert unlocker.supports_command_line("x", version_of=lambda _: None) is True


def test_headless_command_leaves_out_window_only_options():
    options = unlocker.UnlockerOptions(144, 2.5, True, False, headless=True)
    assert unlocker.build_command("HNAUnlocker.exe", GAME, options, ("-x",), status_file=r"C:\s.json", timeout=99999) == [
        "HNAUnlocker.exe", "--headless", "--launch", "--game", GAME, "--fps", "144", "--fov", "2.5",
        "--anti-fade", "on", "--status-file", r"C:\s.json", "--timeout", "3600", "--", "-x"]


def test_headless_needs_a_known_new_enough_version():
    assert unlocker.supports_headless("x", version_of=lambda _: (0, 4, 0))
    assert not unlocker.supports_headless("x", version_of=lambda _: (0, 3, 0))
    assert not unlocker.supports_headless("x", version_of=lambda _: None)


def write_status(path, **values):
    import json
    status = {"format": 1, "app": "HNAUnlocker", "state": "starting", "final": False, "exitCode": None,
              "fps": {"requested": 144, "applied": None},
              "fov": {"requested": 5, "applied": None, "status": "pending", "error": None},
              "antiFade": {"requested": True, "applied": None, "status": "pending", "error": None},
              "error": None, "message": ""}
    status.update(values)
    path.write_text(json.dumps(status), encoding="utf-8")


def test_status_file_is_read_tolerantly_and_summarized(tmp_path):
    path = tmp_path / "status.json"
    assert unlocker.read_status(str(path)) is None
    path.write_text('{"format": 1, "app": "HNA', encoding="utf-8")  # Half-written.
    assert unlocker.read_status(str(path)) is None
    write_status(path, format=3)  # A format this version doesn't know.
    assert unlocker.read_status(str(path)) is None

    write_status(path, state="applied", fps={"requested": 144, "applied": 144},
                 fov={"applied": 5, "status": "active"}, antiFade={"status": "unavailable", "error": "no"})
    outcome, text = unlocker.summarize_status(unlocker.read_status(str(path)))
    assert outcome == "applied" and "144" in text and "5°" in text and "反虚化不可用" in text

    write_status(path, state="error", final=True, exitCode=6, error={"code": "unsupported-game", "message": "old"})
    assert unlocker.summarize_status(unlocker.read_status(str(path))) == ("failed", "old")
    write_status(path, state="stopped", final=True, exitCode=4)
    assert unlocker.summarize_status(unlocker.read_status(str(path)))[0] == "failed"


def test_format_2_trouble_states(tmp_path):
    path = tmp_path / "status.json"
    write_status(path, format=2, state="degraded", final=False, exitCode=None, leftover=["antiFade"],
                 error={"code": "access-lost", "cause": "handle-access-lost", "message": "lost"})
    assert unlocker.trouble(unlocker.read_status(str(path))) == ("degraded", "lost（仍留在游戏中：反虚化）")
    write_status(path, format=2, state="error", final=True, exitCode=5, restoreComplete=True,
                 error={"code": "access-lost", "message": "gone"})
    assert unlocker.trouble(unlocker.read_status(str(path))) == ("stopped", "gone")
    write_status(path, format=2, state="stopped", final=True, exitCode=0)
    assert unlocker.trouble(unlocker.read_status(str(path))) is None
    assert unlocker.trouble(None) is None


def test_attach_command_and_version_gate():
    options = unlocker.UnlockerOptions(60, 0.0, True, True, headless=True)
    command = unlocker.build_command("H.exe", "G.exe", options, status_file="s", timeout=120, attach=True)
    assert command[:4] == ["H.exe", "--headless", "--attach", "--game"] and "--launch" not in command
    assert unlocker.supports_attach("H.exe", lambda path: (0, 5, 0))
    assert not unlocker.supports_attach("H.exe", lambda path: (0, 4, 0))
    assert not unlocker.supports_attach("H.exe", lambda path: None)


def make_controller(session):
    from module.game.local import LocalGameController
    controller = LocalGameController.__new__(LocalGameController)
    controller.logger = Mock()
    controller.game_path = GAME
    controller.unlocker_session = session
    controller._start_directly = Mock(return_value=True)
    controller.is_game_running = Mock(return_value=False)
    return controller


def session(code, *, headless=True, status_file=None):
    from module.game.local import UnlockerSession
    return UnlockerSession("C:/HNAUnlocker.exe", unlocker.UnlockerOptions(120, 0, True, True, headless=headless),
                           Mock(poll=Mock(return_value=code)), status_file)


def test_failed_unlocker_falls_back_to_direct_start_once():
    controller = make_controller(session(3))
    controller.recover_failed_unlocker()
    controller.recover_failed_unlocker()
    controller._start_directly.assert_called_once()
    assert "找不到游戏" in controller.logger.warning.call_args_list[0].args[0]


def test_running_or_successful_unlocker_is_left_alone():
    for code in (None, 0):
        controller = make_controller(session(code))
        controller.recover_failed_unlocker()
        controller._start_directly.assert_not_called()


def test_refusal_by_open_window_hands_over_without_headless(monkeypatch):
    launch = Mock()
    monkeypatch.setattr(unlocker, "launch", launch)
    controller = make_controller(session(unlocker.EXIT_REFUSED))
    controller.recover_failed_unlocker()
    assert launch.call_args.args[2].headless is False
    assert launch.call_args.args[3] == ("-force-d3d12",)  # Game arguments go through HNAUnlocker too.
    controller._start_directly.assert_not_called()


def test_every_launch_uses_direct3d_12_like_the_official_launcher(monkeypatch, tmp_path):
    from module import hna
    from module.game import local
    assert hna.GAME_ARGUMENTS == ("-force-d3d12",)
    command = unlocker.build_command("H.exe", GAME, unlocker.UnlockerOptions(60, 0.0, True, True, headless=True),
                                     hna.GAME_ARGUMENTS)
    assert command[-2:] == ["--", "-force-d3d12"]
    controller = local.LocalGameController.__new__(local.LocalGameController)
    controller.logger, controller.game_path = Mock(), GAME
    ran = []
    monkeypatch.setattr(local.os, "system", lambda line: ran.append(line) or 0)
    assert controller._start_directly()
    assert ran[0].endswith(f'"{GAME}" -force-d3d12')


def test_status_report_is_bounded_and_never_raises(tmp_path):
    path = tmp_path / "status.json"
    clock = iter(range(0, 1000, 10)).__next__
    controller = make_controller(session(None, status_file=str(path)))
    assert controller.report_unlocker_status(30, sleep=lambda _: None, clock=clock) == "pending"

    write_status(path, state="applied", fps={"requested": 120, "applied": 120})
    assert controller.report_unlocker_status(30, sleep=lambda _: None, clock=clock) == "applied"
    write_status(path, state="error", final=True, exitCode=5, error={"code": "patch-failed", "message": "x"})
    assert controller.report_unlocker_status(30, sleep=lambda _: None, clock=clock) == "failed"
    assert "游戏会继续运行" in controller.logger.warning.call_args.args[0]
    assert make_controller(None).report_unlocker_status(1) is None


def test_live_apply_never_starts_hnaunlocker_and_reports_outcomes():
    options = unlocker.UnlockerOptions(90, 5.0, False, True)
    run = Mock()
    assert unlocker.apply_live("x.exe", options, running=lambda: False, run=run) == ("not_running", None)
    run.assert_not_called()  # With nothing running, the same command would open a new HNAUnlocker window.

    run = Mock(return_value=SimpleNamespace(returncode=0))
    assert unlocker.apply_live("x.exe", options, running=lambda: True, run=run,
                               version_of=lambda _: (0, 4, 0)) == ("applied", 0)
    assert run.call_args.args[0] == ["x.exe", "--fps", "90", "--fov", "5", "--anti-fade", "off"]
    assert run.call_args.kwargs["timeout"] == unlocker.LIVE_TIMEOUT

    refused = Mock(return_value=SimpleNamespace(returncode=7))
    assert unlocker.apply_live("x.exe", options, running=lambda: True, run=refused,
                               version_of=lambda _: (0, 4, 0)) == ("failed", 7)
    import subprocess
    slow = Mock(side_effect=subprocess.TimeoutExpired("x", 15))
    assert unlocker.apply_live("x.exe", options, running=lambda: True, run=slow,
                               version_of=lambda _: None)[0] == "timeout"
    assert unlocker.apply_live("x.exe", options, running=lambda: True, run=Mock(),
                               version_of=lambda _: (0, 2, 0))[0] == "unsupported"

    def broken():
        raise OSError("psutil")
    assert unlocker.apply_live("x.exe", options, running=broken, run=Mock())[0] == "unknown"


def test_stop_session_asks_hnaunlocker_to_restore_and_reads_its_answer():
    import subprocess
    run = Mock(return_value=SimpleNamespace(returncode=0))
    assert unlocker.stop_session("x.exe", run=run, version_of=lambda _: (0, 5, 1)) == ("stopped", 0)
    assert run.call_args.args[0] == ["x.exe", "--stop"]  # --stop must be used alone.
    assert run.call_args.kwargs["timeout"] == unlocker.STOP_TIMEOUT
    for code, status in ((5, "restore_failed"), (9, "not_running"), (8, "failed"), (2, "failed")):
        answer = Mock(return_value=SimpleNamespace(returncode=code))
        assert unlocker.stop_session("x.exe", run=answer, version_of=lambda _: (0, 5, 1)) == (status, code)
    slow = Mock(side_effect=subprocess.TimeoutExpired("x", 60))
    assert unlocker.stop_session("x.exe", run=slow, version_of=lambda _: (0, 5, 1)) == ("timeout", None)
    missing = Mock(side_effect=OSError("gone"))
    assert unlocker.stop_session("x.exe", run=missing, version_of=lambda _: (0, 5, 1)) == ("unreachable", None)


def test_stop_session_needs_a_version_with_stop():
    run = Mock()
    for version in ((0, 3, 0), None):  # Too old, or unreadable: --stop might open a window instead.
        assert unlocker.stop_session("x.exe", run=run, version_of=lambda _, v=version: v) == ("unsupported", None)
    run.assert_not_called()


def test_unattended_launch_never_uses_unconfirmed_hnaunlocker(monkeypatch):
    """Scheduled runs and the command line can't ask: until the risk is confirmed in the window, the game
    starts directly, with a log line saying how to turn HNAUnlocker on."""
    from types import SimpleNamespace
    launch = Mock()
    monkeypatch.setattr(unlocker, "launch", launch)
    monkeypatch.setattr(unlocker, "resolve_path", lambda config: "C:/HNAUnlocker.exe")
    controller = make_controller(None)
    values = {"hnaunlocker_enable": True}
    controller._config = SimpleNamespace(get_value=lambda key, default=None: values.get(key, default))

    assert controller._launch_with_unlocker() is False
    launch.assert_not_called()
    assert "确认" in controller.logger.warning.call_args.args[0]

    values["hnaunlocker_risk_accepted"] = True
    assert unlocker.active(controller._config)
    values["hnaunlocker_enable"] = False
    assert not unlocker.active(controller._config)
