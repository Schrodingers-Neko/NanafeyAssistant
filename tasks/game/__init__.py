import os
import sys
import time


from module.accounts.runtime import AccountError, prepare_launch, verify_ready
from module.accounts.switching import renew as renew_login

from utils.date import Date
from utils.console import pause_on_success
from module.game import get_game_controller
from module.logger import log
from module.screen import screen
from module.automation import auto
from module.automation.background_input import WINDOW_WAIT_SECONDS, GameWindowLost, InputInterrupted
from module.automation.windows_input import WindowsInputApi
from module.config import cfg
from module.notification import notif
from module.notification.notification import NotificationLevel
from tasks.base.task_steps import GameRecoveryError
from module.ocr import ocr
from module.localization import tr
from utils.console import is_gui_started
from utils.pause import pause_ctl
from utils.runs import describe_run, idle_without_run_lock
from utils.temporary_graphics import restore_temporary_graphics
from utils.wait import wait_until
from utils.windows_power import task_power_request
from utils.windows_session import process_session_id


# How long to wait, once the window is up, for HNAUnlocker to confirm what it applied. Tasks go on either way.
UNLOCKER_REPORT_SECONDS = 60


class GameClientOutdatedError(RuntimeError):
    """游戏客户端版本过低（供 except 类型判断，勿用文本匹配异常消息）。"""


class GameStartupUnavailable(InputInterrupted, GameRecoveryError):
    """启动时无法确认游戏可用，保留当前游戏现场。"""

    reason = "game_startup_unavailable"


def start(headless=None, *, optimize_graphics=True, screen_ready=None):
    task_power_request.acquire(log)
    log.hr("开始运行", 0)
    from tasks.game.files import update_before_launch
    update_before_launch(cfg)  # Once per run; never fails the run (PLAN.md, M4 step 7).
    if isinstance(getattr(cfg, "bound_account", None), str):
        pause_ctl.checkpoint()
        prepare_launch(cfg)
    try:
        start_game(headless=headless, optimize_graphics=optimize_graphics, screen_ready=screen_ready)
    except GameStartupUnavailable as error:
        layer = getattr(cfg, "_account_layer", None)
        if layer is not None and getattr(layer, "login_prompt_seen", False) is True:
            raise AccountError("account_login_expired", "登录过期，本次未能完成登录，请在客户端重新登录") from error
        raise
    verify_ready(cfg)
    log.hr("完成", 2)


def switch_to_game():
    log.hr("切换到游戏窗口", 0)
    get_game_controller().switch_to_game(force=True)
    log.hr("完成", 2)


def _local_game_process_running(controller):
    try:
        if controller.is_game_running():
            return True
        return WindowsInputApi().process_running(controller.process_name, session_id=process_session_id())
    except Exception as error:
        log.debug(f"暂未确认本地游戏进程状态：{error}")
        return None


def _wait_for_local_foreground(controller, timeout):
    def activate():
        pause_ctl.checkpoint()
        if controller.switch_to_game():
            return True
        if _local_game_process_running(controller) is False:
            raise GameWindowLost("游戏进程已退出，无法激活游戏窗口")
        return False

    activated = wait_until(activate, min(WINDOW_WAIT_SECONDS, timeout))
    pause_ctl.checkpoint()
    if not activated:
        raise GameStartupUnavailable("无法将本地游戏窗口切到前台，已保留游戏现场")


def _wait_for_local_window(controller, timeout):
    if getattr(auto.input_handler, "is_background", False) is not True:
        _wait_for_local_foreground(controller, timeout)
        return
    try:
        auto.input_handler.wait_for_window(min(WINDOW_WAIT_SECONDS, timeout))
    except GameWindowLost as error:
        if _local_game_process_running(controller) is False:
            raise
        raise GameStartupUnavailable(f"游戏窗口持续不可用，已保留游戏现场：{error}") from error
    except InputInterrupted as error:
        raise GameStartupUnavailable(f"游戏窗口持续不可用，已保留游戏现场：{error}") from error
    pause_ctl.checkpoint()


def prepare_local_takeover():
    """让已有本地游戏进入可操作状态，保留游戏进程与对局。"""
    pause_ctl.checkpoint()
    try:
        _wait_for_local_window(get_game_controller(), WINDOW_WAIT_SECONDS)
    except GameWindowLost as error:
        raise GameStartupUnavailable(f"无法接管本地游戏：{error}") from error


def ensure_game_ready():
    """校验本地游戏窗口可操作（workflow 执行前置）。

    与流程编排启动语义一致：游戏未启动或切换失败时记录错误并返回 False，由调用方决定如何终止。
    """
    controller = get_game_controller()
    if not controller.is_game_running():
        log.error("未检测到游戏窗口，workflow 未执行")
        return False
    if getattr(auto.input_handler, 'is_background', False) is True:
        # 后台模式不切换前台：窗口暂时不可操作（例如被最小化）时等待还原，失败时写明原因
        try:
            auto.input_handler.wait_for_window(WINDOW_WAIT_SECONDS)
        except (InputInterrupted, GameWindowLost) as error:
            log.error(f"{error}，workflow 未执行")
            return False
        return True
    if not controller.switch_to_game():
        log.error("切换到游戏窗口失败，workflow 未执行")
        return False
    return True


def start_game(headless=None, *, optimize_graphics=True, screen_ready=None):
    """启动或接管 Nexus Anima，等游戏窗口可操作后返回。可选的就绪回调补充画面识别。

    M7A's Star Rail flow (login automation, "click to enter", screen-graph recognition) was replaced:
    Nexus Anima screen checks arrive with its automation tasks (PLAN.md, milestone M7).
    """
    timeout = getattr(cfg, "start_game_timeout", 10) * 60
    deadline = time.monotonic() + timeout

    def remaining():
        return max(0, deadline - time.monotonic())

    controller = get_game_controller()
    pause_ctl.checkpoint()
    if not controller.start_game_process():
        raise RuntimeError(tr("启动游戏失败"))

    def window_ready():
        pause_ctl.checkpoint()
        if controller.is_game_running():
            return True
        # HNAUnlocker that already failed would otherwise leave us waiting out the whole timeout.
        controller.recover_failed_unlocker()
        if controller.launched_new_process is False and _local_game_process_running(controller) is False:
            raise GameWindowLost("游戏进程已退出")
        return False

    if not wait_until(window_ready, remaining()):
        pause_ctl.checkpoint()
        raise GameStartupUnavailable("等待游戏窗口超时，已保留游戏现场")
    _wait_for_local_window(controller, max(1, remaining()))
    controller.report_unlocker_status(min(UNLOCKER_REPORT_SECONDS, remaining()))
    if screen_ready is not None and not wait_until(screen_ready, remaining()):
        raise GameStartupUnavailable("未能确认游戏起始画面，已保留游戏现场")


def _finish_game_run():
    try:
        restore_temporary_graphics(final=True)
    finally:
        task_power_request.release(log)


def prepare_game_connection(backend, profile):
    if auto.connection != (backend, profile):
        auto.reload_connection()
        screen.reload_profile()


def play_finish_audio():
    log.info("开始播放音频")
    try:
        from playsound3 import playsound
        playsound("./assets/audio/pa.mp3")
        log.info("播放音频完成")
    except Exception as error:
        log.warning(f"播放音频时发生错误：{error}")


def stop(detect_loop=False, *, success=True):
    """执行完成后操作；success 控制非循环运行的退出码和成功等待提示。"""
    pause_ctl.check_stop()
    renew_login(cfg)
    log.hr("停止运行", 0)

    from utils.runs import effective_after_finish
    action = effective_after_finish(cfg.after_finish)
    child = bool(os.getenv("NANAFEY_ROTATION_PARENT"))
    if detect_loop and action == "Loop":
        if cfg.play_audio and not child:
            play_finish_audio()
        after_finish_is_loop()
    else:
        if detect_loop:
            notify_after_finish_not_loop()
        if cfg.play_audio and not child:
            play_finish_audio()
        # 在关闭游戏前优先退出 OCR 避免内存占用
        ocr.exit_ocr()
        if action in ["Exit", "Shutdown", "Sleep", "Hibernate", "Restart", "Logoff", "TurnOffDisplay", "RunScript"]:
            if get_game_controller().shutdown(action, on_stopped=_finish_game_run) is False:
                raise RuntimeError(f"任务完成后的操作失败：{action}")
        else:
            _finish_game_run()
        log.hr("完成", 2)
        if success and not child and action not in ["Shutdown", "Sleep", "Hibernate", "Restart", "Logoff", "TurnOffDisplay", "RunScript"]:
            pause_on_success()
        sys.exit(0 if success else 1)


def after_finish_is_loop(*, preserve_game=False):
    pause_ctl.check_stop()
    if preserve_game:
        log.info("已保留本地游戏现场，等待下一轮定时运行")
    else:
        get_game_controller().stop_game()
    _finish_game_run()
    scheduled_time = cfg.scheduled_time
    wait_time = Date.time_to_seconds(scheduled_time)
    future_time = Date.calculate_future_time(scheduled_time)

    # 图形界面不支持循环模式，提前检查并退出
    if is_gui_started():
        msg = "图形界面启动的任务不支持循环模式。请到「运行」页配置「定时任务」。"
        log.error(msg)
        notif.flush_batch(extra_content=msg, level=NotificationLevel.ERROR)
        log.hr("完成", 2)
        sys.exit(0)

    final_content = cfg.notify_template['ContinueTime'].format(time=future_time)
    log.info(final_content)
    notif.flush_batch(extra_content=final_content, level=NotificationLevel.ALL)
    log.hr("完成", 2)
    # 等待状态退出OCR避免内存占用
    ocr.exit_ocr()
    # 等待期间不操控游戏，让出运行锁，图形界面或其他命令行可以照常运行任务；
    # 到点后若其他任务仍在运行，等它结束再开始下一轮
    with idle_without_run_lock(
            on_wait=lambda holder: log.info(f"等待正在运行的{describe_run(holder)}结束后再开始下一轮"),
            on_unavailable=lambda error: log.warning(f"运行锁不可用（{error}），无法确认是否已有其他任务在运行，照常开始下一轮")):
        # 使用wall clock轮询等待，避免系统休眠后time.sleep剩余时间不准确的问题
        target_time = time.time() + wait_time
        poll_interval = 1 if pause_ctl.enabled else 60
        while True:
            pause_ctl.check_stop()
            remaining = target_time - time.time()
            if remaining <= 0:
                break
            time.sleep(min(poll_interval, remaining))

    # 启动前重新加载配置 #262
    cfg._load_config()


def notify_after_finish_not_loop():
    # Nanafey Assistant: M7A appended the time HSR's stamina refills here. Nexus Anima has no reading yet.
    notif.flush_batch()
