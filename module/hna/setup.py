"""Install or update HNAUnlocker from its official release.

Nanafey doesn't ship HNAUnlocker inside its own package: a copy that runs without an installer must
carry the .NET and Windows App runtimes (about 245 MB), and it would update itself into a second copy.
Instead Nanafey downloads the official Setup.exe pinned below, checks its size and SHA-256, and runs it
silently. The installer fetches any missing Microsoft runtimes and keeps HNAUnlocker's own updater.

Nothing here runs during tasks: the user starts it from the settings page.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from dataclasses import dataclass
from typing import Callable

from module.localization import tr

from . import unlocker


@dataclass(frozen=True)
class Release:
    version: tuple[int, int, int]
    tag: str
    name: str
    size: int
    sha256: str

    @property
    def url(self):
        return f"https://github.com/Schrodingers-Neko/HNAUnlocker/releases/download/{self.tag}/{self.name}"

    @property
    def label(self):
        return ".".join(map(str, self.version))


# Bump together with the command-line features Nanafey relies on. Values from the release's SHA256SUMS.txt.
RELEASE = Release(
    version=(0, 5, 0),
    tag="v0.5.0",
    name="HNAUnlocker-0.5.0-win-x64-Setup.exe",
    size=36060292,
    sha256="5666e0fb26c8ec0a778052b2a09589d6a6541a585043cd32aa50d03c8ee8942b",
)

# The installer may also download and install the .NET 8 and Windows App runtimes on a fresh PC.
INSTALL_TIMEOUT = 15 * 60
# Inno Setup exit codes worth explaining (https://jrsoftware.org/ishelp/topic_setupexitcodes.htm).
_EXIT_MESSAGES = {
    1: "安装程序无法启动",
    2: "安装在开始前被取消",
    5: "安装被取消",
    7: "准备安装时失败，通常是无法下载或安装所需的 Microsoft 运行时，请检查网络后重试",
    8: "安装需要重启电脑后才能完成，请重启后再试",
}


class InstallError(RuntimeError):
    """A failure with a message the user can act on."""


@dataclass(frozen=True)
class Status:
    path: str | None
    version: tuple[int, int, int] | None

    @property
    def usable(self):
        """Found, and new enough for Nanafey's command line (unknown versions are given the benefit)."""
        return self.path is not None and (self.version is None or tuple(self.version) >= unlocker.MIN_VERSION)

    @property
    def update_available(self):
        return self.path is None or (self.version is not None and tuple(self.version) < RELEASE.version)


def status(config) -> Status:
    path = unlocker.resolve_path(config)
    return Status(path, unlocker.file_version(path) if path else None)


def auto_update_block(config, status=None, *, running=None, installed_path=None) -> str:
    """Why HNAUnlocker can't be updated automatically right now, or "" when it can.

    Automatic updates only bring a copy the user installed through its installer up to the release
    this Nanafey pins. They never install HNAUnlocker where there was none, never replace a copy the
    user pointed Nanafey to themselves, and wait while HNAUnlocker runs (the installer can't replace it).
    "running" is the only reason worth trying again later in the same session.
    """
    if not config.get_value("hnaunlocker_enable", True):
        return "disabled"
    status = status or globals()["status"](config)
    if status.path is None:
        return "not_installed"
    if status.version is None or tuple(status.version) >= RELEASE.version:
        return "current"
    installed = (installed_path or unlocker.installed_path)()
    if installed is None or os.path.normcase(os.path.abspath(installed)) != os.path.normcase(os.path.abspath(status.path)):
        return "custom"
    if (running or is_running)():
        return "running"
    return ""


def is_running():
    import psutil
    for process in psutil.process_iter(attrs=["name"]):
        if (process.info["name"] or "").lower() == "hnaunlocker.exe":
            return True
    return False


def sha256_of(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _is_release_file(path, release):
    try:
        return os.path.getsize(path) == release.size and sha256_of(path) == release.sha256
    except OSError:
        return False


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _download(release, target, log, progress, cancel_check):
    from module.update.downloader import DownloadError, Downloader

    if _is_release_file(target, release):
        log("info", f"使用已下载的 HNAUnlocker 安装程序：{target}")
        return
    _remove(target)  # A partial or different file must not be resumed into the verified one.
    aria2 = os.path.abspath(os.path.join("assets", "binary", "aria2c.exe"))
    downloader = Downloader(release.url, target, release.name, sha256=release.sha256,
                            aria2_path=aria2 if os.path.isfile(aria2) else None,
                            log_fn=log, progress_fn=progress, cancel_check=cancel_check)
    try:
        downloader.download()
    except DownloadError as error:
        _remove(target)
        raise InstallError(tr("下载 HNAUnlocker 失败：{error}").format(error=error)) from error
    if not _is_release_file(target, release):
        _remove(target)
        raise InstallError(tr("HNAUnlocker 安装程序校验失败，已删除，请重试"))


def install(config, *, release=RELEASE, folder=None,
            log: Callable[[str, str], None] | None = None,
            progress=None, cancel_check=None,
            run=subprocess.run, running=is_running) -> Status:
    """Download, verify and silently run the official installer. Raises InstallError on failure."""
    log = log or (lambda level, message: None)
    if sys.platform != "win32":
        raise InstallError(tr("HNAUnlocker 仅支持 Windows"))
    if running():
        # The installer refuses to replace a running HNAUnlocker and would fail silently.
        raise InstallError(tr("HNAUnlocker 正在运行，请先关闭 HNAUnlocker（以及通过它启动的游戏）后再安装"))

    if folder is None:
        from utils import paths
        folder = os.path.join(paths.cache_dir(), "HNAUnlocker")
    os.makedirs(folder, exist_ok=True)
    setup = os.path.join(folder, release.name)
    _download(release, setup, log, progress, cancel_check)
    if not _is_release_file(setup, release):  # Checked again right before it runs with admin rights.
        _remove(setup)
        raise InstallError(tr("HNAUnlocker 安装程序校验失败，已删除，请重试"))

    setup_log = os.path.join(folder, "install.log")
    command = [setup, "/SP-", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOCANCEL", f"/LOG={setup_log}"]
    log("info", f"正在安装 HNAUnlocker {release.label}")
    try:
        result = run(command, timeout=INSTALL_TIMEOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as error:
        raise InstallError(tr("安装 HNAUnlocker 超过 {minutes} 分钟仍未完成，已停止。安装日志：{log}").format(
            minutes=INSTALL_TIMEOUT // 60, log=setup_log)) from error
    except OSError as error:
        raise InstallError(tr("无法运行 HNAUnlocker 安装程序：{error}").format(error=error)) from error
    if result.returncode != 0:
        reason = tr(_EXIT_MESSAGES[result.returncode]) if result.returncode in _EXIT_MESSAGES else tr("安装失败")
        raise InstallError(tr("{reason}（退出码 {code}）。安装日志：{log}").format(
            reason=reason, code=result.returncode, log=setup_log))

    path = unlocker.installed_path()
    installed = Status(path, unlocker.file_version(path) if path else None)
    if not installed.usable:
        raise InstallError(tr("安装程序已结束，但没有找到可用的 HNAUnlocker。安装日志：{log}").format(log=setup_log))
    _remove(setup)
    configured = config.get_value("hnaunlocker_path") or ""
    if configured and os.path.normcase(os.path.abspath(configured)) != os.path.normcase(path):
        found = os.path.isfile(configured)
        if not Status(configured if found else None, unlocker.file_version(configured) if found else None).usable:
            # A missing or outdated custom copy would keep shadowing the one just installed.
            config.set_value("hnaunlocker_path", "")
            log("info", f"已停用旧的自定义 HNAUnlocker 路径：{configured}")
    log("info", f"HNAUnlocker 已安装：{path}")
    return installed
