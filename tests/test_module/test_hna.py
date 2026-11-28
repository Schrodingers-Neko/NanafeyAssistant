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
        "hnaunlocker_exit_with_game": True}.get(key, default))
    options = unlocker.UnlockerOptions.from_config(config)
    assert options == unlocker.UnlockerOptions(fps=480, fov=-60.0, anti_fade=False, exit_with_game=True)
    assert unlocker.build_command("HNAUnlocker.exe", GAME, options, ("-popupwindow",)) == [
        "HNAUnlocker.exe", "--launch", "--game", GAME, "--fps", "480", "--fov", "-60",
        "--anti-fade", "off", "--exit-with-game", "on", "--minimized", "--", "-popupwindow"]


def test_launch_is_detached_and_runs_from_unlocker_folder(tmp_path):
    exe = tmp_path / "HNAUnlocker.exe"
    popen = Mock()
    unlocker.launch(str(exe), GAME, unlocker.UnlockerOptions(120, 0.0, True, True), popen=popen)
    args, kwargs = popen.call_args
    assert args[0][:4] == [str(exe), "--launch", "--game", GAME]
    assert kwargs["cwd"] == str(tmp_path)


def test_resolve_path_prefers_configured_then_falls_back(tmp_path, monkeypatch):
    configured = tmp_path / "custom" / "HNAUnlocker.exe"
    installed = tmp_path / "installed" / "HNAUnlocker.exe"
    for path in (configured, installed):
        path.parent.mkdir()
        path.write_bytes(b"")
    monkeypatch.setattr(unlocker, "BUNDLED_PATH", str(tmp_path / "missing.exe"))
    monkeypatch.setattr(unlocker, "INSTALLED_PATH", str(installed))
    config = SimpleNamespace(get_value=lambda key, default=None: str(configured))
    assert unlocker.resolve_path(config) == str(configured)
    config = SimpleNamespace(get_value=lambda key, default=None: "")
    assert unlocker.resolve_path(config) == str(installed)
    monkeypatch.setattr(unlocker, "INSTALLED_PATH", str(tmp_path / "nothing.exe"))
    assert unlocker.resolve_path(config) is None


def test_old_unlocker_without_command_line_is_detected():
    assert unlocker.supports_command_line("x", version_of=lambda _: (0, 2, 0)) is False
    assert unlocker.supports_command_line("x", version_of=lambda _: (0, 3, 0)) is True
    assert unlocker.supports_command_line("x", version_of=lambda _: None) is True
