"""Unattended game updates (PLAN.md, M4 step 7).

Before the game is started for a run, and as the `game_update` / `game_pre_download` tasks. Nothing
here raises: an update that fails or doesn't finish in time is logged and notified, and the run goes on
with the installed version. That version still starts, because an update changes no game file until
everything is downloaded and checked; what was downloaded is kept for the next try.
"""
import time

from module.config import cfg
from module.logger import log
from module.notification import notif
from module.notification.notification import NotificationLevel

AUTO_UPDATE = "game_auto_update"
TIME_LIMIT = "update_game_timeout"       # Hours
LIMIT_RANGE = (1, 24)
REPORT_SECONDS = 60
RECHECK_SECONDS = 60 * 60   # A restart within the same round (recovery) doesn't check again.

_last_check = None

BUSY_TEXT = {
    "game_running": "游戏正在运行，无法更新",
    "unlocker_running": "HNAUnlocker 正在运行，无法更新",
    "files_busy": "另一个更新、修复或预下载正在进行",
    "no_space": "游戏所在的磁盘空间不足",
    "swap_failed": "替换文件时出错，已还原到更新前的状态",
    "rollback_failed": "替换文件时出错，且有文件没能还原，请在「设置 → 游戏与启动 → 校验游戏文件」中修复",
    "unsafe_path": "官方文件列表中有指向游戏文件夹外的路径，已停止",
}


def time_limit(config=cfg):
    """Seconds an unattended update may take (the update-game timeout setting, in hours)."""
    try:
        hours = int(config.get_value(TIME_LIMIT, 12))
    except (TypeError, ValueError):
        hours = 12
    low, high = LIMIT_RANGE
    return min(high, max(low, hours)) * 3600


def _size(count):
    return f"{count / 1024 ** 3:.2f} GB" if count >= 1024 ** 3 else f"{count / 1024 ** 2:.1f} MB"


class _Reporter:
    """Logs progress about once a minute, so a long download shows it's alive without flooding the log."""

    def __init__(self, label):
        self.label, self.last = label, 0.0

    def __call__(self, stage, done, total, downloaded):
        now = time.monotonic()
        if stage == "apply":
            log.info(f"{self.label}：正在替换文件")
        elif now - self.last >= REPORT_SECONDS and total:
            self.last = now
            what = "检查本地文件" if stage == "check" else "下载"
            log.info(f"{self.label}：{what} {_size(done)} / {_size(total)}（{done * 100 // total}%）")


def _cancelled(deadline):
    from utils.pause import pause_ctl

    def cancelled():
        return time.monotonic() > deadline or pause_ctl.stop_requested
    return cancelled


def _after_stop():
    """A stop request ended the download: end the run the usual way (RunStopRequested)."""
    from utils.pause import pause_ctl
    if pause_ctl.stop_requested:
        pause_ctl.checkpoint()


def update_game(config=cfg, *, limit=None):
    """Update the selected client if the server has a newer version.

    Returns "updated", "up_to_date", "no_game", "busy", "unfinished" (time limit) or "failed".
    """
    from module.hna import game_files

    log.hr("检查游戏更新", 2)
    folder = game_files.game_folder(config)
    if folder is None:
        log.info("未找到游戏，跳过更新检查")
        return "no_game"
    try:
        status, main, _pre = game_files.check(config)
    except Exception as error:
        log.warning(f"检查游戏更新失败，本次使用已安装的版本：{error}")
        return "failed"
    if not status.update_available:
        log.info(f"游戏已是最新版本 {status.installed}")
        return "up_to_date"

    versions = f"{status.installed or '未知版本'} → {status.latest}"
    log.info(f"发现游戏更新 {versions}，开始更新")
    notif.notify(content=f"发现游戏更新 {versions}，开始下载", level=NotificationLevel.ALL)
    limit = time_limit(config) if limit is None else limit
    try:
        remote = game_files.fetch_remote(status.server, main)
        result = game_files.run_update(folder, remote, settings=game_files.download_settings(config),
                                       progress=_Reporter("更新游戏"),
                                       cancelled=_cancelled(time.monotonic() + limit))
    except game_files.Busy as error:
        text = BUSY_TEXT.get(error.args[0], error.args[0])
        log.warning(f"{text}，本次跳过更新")
        notif.notify(content=f"游戏更新 {versions} 未进行：{text}", level=NotificationLevel.ALL)
        return "busy"
    except Exception as error:
        log.error(f"更新游戏失败，本次使用已安装的版本：{error}")
        notif.notify(content=f"游戏更新 {versions} 失败：{error}", level=NotificationLevel.ERROR)
        return "failed"

    if result.ok:
        log.info(f"游戏已更新到 {result.version}")
        notif.notify(content=f"游戏已更新到 {result.version}", level=NotificationLevel.ALL)
        return "updated"
    if result.cancelled:
        _after_stop()
        log.warning(f"游戏更新未能在 {limit // 3600} 小时内完成，已下载的部分会保留，下次继续；本次使用已安装的版本")
        notif.notify(content=f"游戏更新 {versions} 未在时限内完成，下次运行时继续", level=NotificationLevel.ALL)
        return "unfinished"
    if result.error:
        reason = BUSY_TEXT.get(result.error, result.error)
    else:
        path, why = next(iter(result.failed.items()))
        reason = f"{path}：{why}"
    log.error(f"游戏更新失败：{reason}；本次使用已安装的版本")
    notif.notify(content=f"游戏更新 {versions} 失败：{reason}", level=NotificationLevel.ERROR)
    return "busy" if result.error in ("game_running", "unlocker_running") else "failed"


def predownload_game(config=cfg, *, limit=None):
    """Download the pre-download version's new data, when the server offers one.

    Returns "done", "none" (nothing to pre-download), "no_game", "busy", "unfinished" or "failed".
    """
    from module.hna import game_files

    log.hr("检查预下载", 2)
    folder = game_files.game_folder(config)
    if folder is None:
        log.info("未找到游戏，跳过预下载")
        return "no_game"
    try:
        status, main, pre = game_files.check(config)
    except Exception as error:
        log.warning(f"检查预下载失败：{error}")
        return "failed"
    if status.update_available:
        log.info(f"游戏需要先更新到 {status.latest}，跳过预下载")
        return "none"
    if not status.predownload_available or pre is None:
        log.info("暂无可预下载的版本")
        return "none"
    log.info(f"开始预下载 {status.predownload}")
    limit = time_limit(config) if limit is None else limit
    try:
        installed = game_files.fetch_remote(status.server, main)
        result = game_files.run_predownload(folder, status.server, pre, installed,
                                            settings=game_files.download_settings(config), progress=_Reporter("预下载"),
                                            cancelled=_cancelled(time.monotonic() + limit))
    except game_files.Busy as error:
        log.warning(f"{BUSY_TEXT.get(error.args[0], error.args[0])}，本次跳过预下载")
        return "busy"
    except Exception as error:
        log.error(f"预下载失败：{error}")
        notif.notify(content=f"预下载 {status.predownload} 失败：{error}", level=NotificationLevel.ERROR)
        return "failed"
    if result.ok:
        log.info(f"{status.predownload} 已预下载完成")
        notif.notify(content=f"{status.predownload} 已预下载完成，正式更新时只需替换文件", level=NotificationLevel.ALL)
        return "done"
    if result.cancelled:
        _after_stop()
        log.warning("预下载未在时限内完成，已下载的部分会保留，下次继续")
        return "unfinished"
    reason = BUSY_TEXT.get(result.error, result.error) or f"{len(result.failed)} 个数据块下载失败"
    log.error(f"预下载失败：{reason}")
    notif.notify(content=f"预下载 {status.predownload} 失败：{reason}", level=NotificationLevel.ERROR)
    return "failed"


def update_before_launch(config=cfg):
    """Before the game is started: update it if that's on and the server has a newer version.

    At most once an hour, so a recovery restart doesn't check again but each round of a loop does.
    Skipped when the game is already running (it can't be updated then, and the run uses it as it is).
    A stop request still ends the run; anything else only gets logged.
    """
    global _last_check
    now = time.monotonic()
    if _last_check is not None and now - _last_check < RECHECK_SECONDS:
        return None
    _last_check = now
    from module.hna import content
    if not content.NETWORK_ENABLED or not config.get_value(AUTO_UPDATE, True):
        return None
    from module.hna.sophon.repair import refuse_reason
    if refuse_reason() == "game_running":
        log.info("游戏已在运行，跳过更新检查")
        return None
    from utils.pause import RunStopRequested
    try:
        return update_game(config)
    except RunStopRequested:
        raise
    except Exception:
        log.exception("自动更新游戏时发生意外错误，本次使用已安装的版本")
        return "failed"
