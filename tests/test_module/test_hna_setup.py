import hashlib
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from module.hna import setup, unlocker

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="HNAUnlocker installs on Windows only")

PAYLOAD = b"official installer bytes"


def release(payload=PAYLOAD):
    return setup.Release((0, 3, 0), "v0.3.0", "HNAUnlocker-0.3.0-win-x64-Setup.exe",
                         len(payload), hashlib.sha256(payload).hexdigest())


class Config:
    def __init__(self, **values):
        self.values = values

    def get_value(self, key, default=None):
        return self.values.get(key, default)

    def set_value(self, key, value):
        self.values[key] = value


@pytest.fixture
def installed(tmp_path, monkeypatch):
    """Pretend the installer puts HNAUnlocker 0.3.0 into tmp_path/installed."""
    exe = tmp_path / "installed" / "HNAUnlocker.exe"
    monkeypatch.setattr(unlocker, "registered_path", lambda: None)
    monkeypatch.setattr(unlocker, "INSTALLED_PATH", str(exe))
    monkeypatch.setattr(unlocker, "file_version", lambda path: (0, 3, 0) if "installed" in path else (0, 2, 0))

    def run(command, **kwargs):
        exe.parent.mkdir(exist_ok=True)
        exe.write_bytes(b"exe")
        return SimpleNamespace(returncode=0)

    return exe, Mock(side_effect=run)


@pytest.fixture
def download(monkeypatch):
    """Downloader stand-in that writes the given bytes to the target."""
    from module.update import downloader

    def make(payload=PAYLOAD):
        def init(self, url, dest_path, file_name, **kwargs):
            self.dest_path, self.url = dest_path, url

        def run(self):
            with open(self.dest_path, "wb") as stream:
                stream.write(payload)

        fake = type("FakeDownloader", (), {"__init__": init, "download": run})
        monkeypatch.setattr(downloader, "Downloader", fake)
        return fake

    return make


def test_downloads_verifies_and_runs_silent_installer(tmp_path, installed, download):
    exe, run = installed
    download()
    folder = tmp_path / "cache"

    result = setup.install(Config(), release=release(), folder=str(folder), run=run, running=lambda: False)

    assert result.path == str(exe) and result.usable
    command = run.call_args.args[0]
    assert command[0] == str(folder / release().name)
    assert {"/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"} <= set(command)
    assert run.call_args.kwargs["timeout"] == setup.INSTALL_TIMEOUT
    assert not (folder / release().name).exists()  # The installer is removed after a good install.


def test_tampered_download_is_deleted_and_never_run(tmp_path, installed, download):
    _, run = installed
    download(b"something else entirely!")
    folder = tmp_path / "cache"

    with pytest.raises(setup.InstallError, match="校验失败"):
        setup.install(Config(), release=release(), folder=str(folder), run=run, running=lambda: False)

    run.assert_not_called()
    assert not (folder / release().name).exists()


def test_refuses_while_hnaunlocker_runs(tmp_path, installed):
    _, run = installed
    with pytest.raises(setup.InstallError, match="正在运行"):
        setup.install(Config(), release=release(), folder=str(tmp_path), run=run, running=lambda: True)
    run.assert_not_called()


@pytest.mark.parametrize("code, message", [(7, "Microsoft 运行时"), (8, "重启"), (99, "安装失败")])
def test_installer_exit_codes_are_explained(tmp_path, installed, download, code, message):
    download()
    run = Mock(return_value=SimpleNamespace(returncode=code))
    with pytest.raises(setup.InstallError, match=message) as error:
        setup.install(Config(), release=release(), folder=str(tmp_path), run=run, running=lambda: False)
    assert f"退出码 {code}" in str(error.value) and "install.log" in str(error.value)


def test_installer_timeout_stops_with_clear_error(tmp_path, installed, download):
    download()
    run = Mock(side_effect=subprocess.TimeoutExpired("setup", setup.INSTALL_TIMEOUT))
    with pytest.raises(setup.InstallError, match="仍未完成"):
        setup.install(Config(), release=release(), folder=str(tmp_path), run=run, running=lambda: False)


def test_missing_result_is_a_failure_not_success(tmp_path, installed, download):
    download()
    run = Mock(return_value=SimpleNamespace(returncode=0))  # Exits 0 but installs nothing.
    with pytest.raises(setup.InstallError, match="没有找到可用的 HNAUnlocker"):
        setup.install(Config(), release=release(), folder=str(tmp_path / "cache"), run=run, running=lambda: False)


def test_outdated_custom_path_is_cleared_but_working_one_kept(tmp_path, installed, download):
    exe, run = installed
    download()
    old = tmp_path / "old" / "HNAUnlocker.exe"
    old.parent.mkdir()
    old.write_bytes(b"old")  # file_version reports 0.2.0 for it.
    config = Config(hnaunlocker_path=str(old))
    setup.install(config, release=release(), folder=str(tmp_path / "a"), run=run, running=lambda: False)
    assert config.values["hnaunlocker_path"] == ""


def test_status_reports_missing_old_and_current(monkeypatch, tmp_path):
    monkeypatch.setattr(unlocker, "resolve_path", lambda config: None)
    assert not setup.status(Config()).usable and setup.status(Config()).update_available
    assert not setup.Status("x", (0, 2, 0)).usable
    assert setup.Status("x", setup.RELEASE.version).usable
    assert not setup.Status("x", setup.RELEASE.version).update_available
    assert setup.Status("x", None).usable  # An unreadable version isn't treated as broken.


def test_registered_install_folder_is_used(tmp_path):
    assert unlocker.registered_path(lambda: f'"{tmp_path}"') == str(tmp_path / "HNAUnlocker.exe")
    assert unlocker.registered_path(lambda: None) is None


def test_pinned_release_matches_published_checksum():
    assert setup.RELEASE.url == (
        "https://github.com/Schrodingers-Neko/HNAUnlocker/releases/download/v0.5.0/"
        "HNAUnlocker-0.5.0-win-x64-Setup.exe")
    assert len(setup.RELEASE.sha256) == 64 and setup.RELEASE.version >= unlocker.ATTACH_VERSION


def test_automatic_updates_only_bring_an_installed_copy_up_to_the_pin():
    def config(enabled=True):
        return SimpleNamespace(get_value=lambda key, default=None: enabled if key == "hnaunlocker_enable" else default)

    installed = "C:/Program Files/HNAUnlocker/HNAUnlocker.exe"
    old = setup.Status(installed, (0, 4, 0))

    def block(status, *, enabled=True, running=False, path=installed):
        return setup.auto_update_block(config(enabled), status, running=lambda: running, installed_path=lambda: path)

    assert block(old) == ""
    assert block(old, running=True) == "running"           # Waits for HNAUnlocker to exit.
    assert block(old, enabled=False) == "disabled"
    assert block(setup.Status(None, None)) == "not_installed"  # Never installs it unasked.
    assert block(setup.Status(installed, setup.RELEASE.version)) == "current"
    assert block(setup.Status(installed, None)) == "current"    # Unknown version: leave it alone.
    assert block(setup.Status("D:/Tools/HNAUnlocker.exe", (0, 4, 0))) == "custom"  # The user's own copy.
    assert block(old, path=None) == "custom"
