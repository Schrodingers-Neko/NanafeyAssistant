import os
import sys
import time
import psutil
import getpass
import subprocess
from dataclasses import dataclass, field, replace
from utils import clipboard
from utils.desktop_twin import in_desktop_twin
from typing import Optional
from module.config.config import Config
from module.game.base import GameControllerBase
from utils.logger.logger import Logger
from utils.temporary_graphics import recover_temporary_graphics, restore_temporary_graphics


@dataclass
class UnlockerSession:
    """The HNAUnlocker process this controller started for the current launch."""
    path: str
    options: object
    process: object
    status_file: str | None = None
    recovered: bool = field(default=False)


class LocalGameController(GameControllerBase):
    def __init__(self, cfg: Config, logger: Optional[Logger] = None) -> None:
        super().__init__(script_path=None, logger=logger)
        self.game_path = ""
        self.process_name = ""
        self.window_name = ""
        self.window_class = 'UnityWndClass'
        self.launched_new_process: bool | None = None
        self.unlocker_session: UnlockerSession | None = None
        self.reload_config(cfg)

    def reload_config(self, cfg: Config) -> None:
        """从最新配置同步本地游戏控制器参数。"""
        self.script_path = os.path.normpath(cfg.script_path) if cfg.script_path else None
        self.game_path = os.path.normpath(cfg.game_path)
        self.process_name = cfg.game_process_name
        self.window_name = cfg.game_title_name
        self.launch_method = cfg.get_value("game_launch_method", "direct")
        self._config = cfg

    def start_game_process(self) -> bool:
        """启动游戏。直启标记为 True，复用游戏标记为 False，渠道启动的归属待确认。"""
        self.launched_new_process = None
        self.unlocker_session = None  # Only a session started by this call is checked and reported.
        # 包括图形界面的“启动游戏”：先恢复已退出任务的备份，不给手动启动降画质。
        if self.logger is not None:
            recover_temporary_graphics(self.logger)
        if self.is_game_running():
            self.launched_new_process = False
            self.log_info("游戏已运行，复用现有游戏窗口")
            self._attach_if_needed()
            return True

        from utils.windows_session import process_session_id

        if in_desktop_twin():
            from utils.desktop_twin import check_game_config
            check_game_config(self._config, process_session_id())

        if not os.path.exists(self.game_path):
            self.log_error(f"游戏路径不存在：{self.game_path}")
            return False

        if self.launch_method != "direct":
            self.log_error(f"未知的游戏启动方式：{self.launch_method}")
            return False

        from module.automation.windows_input import WindowsInputApi

        if WindowsInputApi().process_running(self.process_name, session_id=process_session_id()):
            self.launched_new_process = False
            self.log_info("游戏进程已在运行，等待游戏窗口就绪")
            self._attach_if_needed()
            return True

        if self._launch_with_unlocker():
            return True
        return self._start_directly()

    def _attach_if_needed(self) -> None:
        """A run found the game already open (e.g. from the official launcher): apply HNAUnlocker to it,
        under the same once-per-game-process rule as the window. Never raises."""
        try:
            from module.hna import attach, process
            scan = process.scan()
            if not attach.should_auto_attach(self._config, scan):
                return
            self.log_info("游戏已打开但没有 HNAUnlocker，正在让 HNAUnlocker 附加到游戏")
            result = attach.attach(self._config, scan.game_pid, wait=60)
        except Exception as error:
            self.log_warning(f"让 HNAUnlocker 附加到游戏时出错：{error}；任务继续进行")
            return
        if result.outcome == "applied":
            self.log_info(f"HNAUnlocker 已附加到游戏：{result.text}")
        elif result.outcome == "pending":
            self.log_info("HNAUnlocker 已附加，仍在等待游戏加载；任务继续进行")
        elif result.outcome == "unsupported":
            self.log_info("当前 HNAUnlocker 版本不支持附加到已打开的游戏（需要 0.5.0 或以上），本次不应用帧率等设置")
        elif result.outcome == "not_installed":
            self.log_info("未安装 HNAUnlocker，本次不应用帧率、视场角和反虚化")
        elif result.outcome == "failed":
            self.log_warning(f"HNAUnlocker 未能附加到游戏：{result.text}；任务继续进行")

    def _start_directly(self) -> bool:
        game_folder = self.game_path.rpartition('\\')[0]
        from module.hna import GAME_ARGUMENTS
        arguments = " ".join(GAME_ARGUMENTS)
        if not os.system(f'cmd /C start "" /D "{game_folder}" "{self.game_path}" {arguments}'):
            self.launched_new_process = True
            self.log_info(f"游戏启动：{self.game_path}")
            return True
        else:
            self.log_error("启动游戏时发生错误")
            try:
                # 为什么有的用户环境变量内没有cmd呢？
                subprocess.Popen([self.game_path, *GAME_ARGUMENTS], cwd=game_folder)
                self.launched_new_process = True
                self.log_info(f"游戏启动：{self.game_path}")
                return True
            except Exception as e:
                self.log_error(f"启动游戏时发生错误：{e}")
            return False

    def _launch_with_unlocker(self) -> bool:
        """Start the game through HNAUnlocker when enabled and available. False means: start it directly."""
        self.unlocker_session = None
        from module.hna import unlocker
        if not unlocker.enabled(self._config):
            return False
        if not unlocker.active(self._config):
            self.log_warning("还没有确认 HNAUnlocker 的使用风险，本次直接启动游戏（不应用帧率、视场角和反虚化）。"
                             "在助手主页点击 HNAUnlocker 标签确认后即可使用")
            return False
        path = unlocker.resolve_path(self._config)
        if path is None:
            self.log_warning("未找到 HNAUnlocker，本次直接启动游戏（不应用帧率、视场角和反虚化）。可在“设置 → 游戏 → HNAUnlocker 程序”中安装")
            return False
        if not unlocker.supports_command_line(path):
            version = ".".join(map(str, unlocker.file_version(path) or ()))
            self.log_warning(f"HNAUnlocker {version} 不支持命令行启动，本次直接启动游戏。可在“设置 → 游戏 → HNAUnlocker 程序”中更新")
            return False
        options = unlocker.UnlockerOptions.from_config(self._config)
        status_file = None
        extra = {}
        if options.headless and not unlocker.supports_headless(path):
            self.log_info("当前 HNAUnlocker 不支持后台运行（需要 0.4.0 或以上），改为显示 HNAUnlocker 窗口")
            options = replace(options, headless=False)
        if options.headless:
            status_file = unlocker.status_file_path()
            os.makedirs(os.path.dirname(status_file), exist_ok=True)
            try:
                os.remove(status_file)  # A snapshot from an earlier session must not be read as this one.
            except OSError:
                pass
            timeout = int(self._config.get_value("start_game_timeout", 10) or 10) * 60
            extra = {"status_file": status_file, "timeout": timeout}
        try:
            from module.hna import GAME_ARGUMENTS
            process = unlocker.launch(path, self.game_path, options, GAME_ARGUMENTS, **extra)
        except OSError as error:
            self.log_error(f"启动 HNAUnlocker 失败：{error}，改为直接启动游戏")
            return False
        self.unlocker_session = UnlockerSession(path, options, process, status_file)
        self.launched_new_process = True
        mode = "后台" if options.headless else "窗口"
        self.log_info(f"通过 HNAUnlocker（{mode}模式）启动游戏：{self.game_path}")
        return True

    def recover_failed_unlocker(self) -> None:
        """While waiting for the game window: if HNAUnlocker already exited with an error, say why and
        start the game another way once, instead of waiting out the whole start timeout. Never raises."""
        session = getattr(self, "unlocker_session", None)
        if session is None or session.recovered:
            return
        try:
            code = session.process.poll()
        except Exception:
            return
        from module.hna import unlocker
        if code is None or code == unlocker.EXIT_OK:
            return
        session.recovered = True
        self.log_warning(f"{unlocker.exit_reason(code)}（退出码 {code}）")
        if code == unlocker.EXIT_REFUSED and session.options.headless:
            # A visible HNAUnlocker window refuses headless sessions; it accepts the same options without it.
            try:
                from module.hna import GAME_ARGUMENTS
                unlocker.launch(session.path, self.game_path, replace(session.options, headless=False),
                                GAME_ARGUMENTS)
                self.log_info("已有 HNAUnlocker 窗口，改由该窗口启动游戏")
                return
            except OSError as error:
                self.log_error(f"无法交给已打开的 HNAUnlocker：{error}")
        if self.is_game_running():
            return
        self.log_warning("改为直接启动游戏（不应用帧率、视场角和反虚化）")
        self._start_directly()

    def report_unlocker_status(self, timeout=60.0, *, sleep=time.sleep, clock=time.monotonic) -> str | None:
        """After the window appears, log what headless HNAUnlocker applied. Waits at most `timeout`
        seconds and never raises; returns "applied", "failed", "pending" or None (no status file)."""
        session = getattr(self, "unlocker_session", None)
        if session is None or not session.status_file:
            return None
        from module.hna import unlocker
        deadline = clock() + timeout
        outcome, text = "pending", ""
        while True:
            status = unlocker.read_status(session.status_file)
            if status is not None:
                outcome, text = unlocker.summarize_status(status)
                if outcome != "pending" or status.get("final"):
                    break
            if clock() >= deadline:
                break
            try:
                if session.process.poll() is not None and status is None:
                    break
            except Exception:
                break
            sleep(1)
        if outcome == "applied":
            self.log_info(f"HNAUnlocker 已应用：{text}")
        elif outcome == "failed":
            self.log_warning(f"HNAUnlocker 未能应用设置：{text}。游戏会继续运行，但不应用帧率、视场角和反虚化")
        else:
            self.log_info(f"HNAUnlocker 仍在等待游戏加载{('：' + text) if text else ''}，任务继续进行")
        return outcome

    def is_game_running(self) -> bool:
        running = super().is_game_running()
        if not running and sys.platform == "win32":
            # The configured title may not match the real one yet: look the window up by process.
            from module.hna import window
            if window.find_window(self.process_name)[0]:
                window.sync_title(self._config, self.logger)
                self.window_name = self._config.get_value("game_title_name")
                running = super().is_game_running()
        return running

    @staticmethod
    def terminate_named_process(target_process_name, termination_timeout=10, *, executable=None):
        """
        根据进程名终止属于当前用户和当前桌面会话的进程。

        参数:
        - target_process_name (str): 要终止的进程名。
        - termination_timeout (int, optional): 终止进程前等待的超时时间（秒）。
        - executable (str, optional): 要求实际可执行文件路径相符。

        返回值:
        - bool: 如果成功终止进程则返回True，否则返回False。
        """
        current_user = getpass.getuser()
        session_id = None
        if sys.platform == "win32":
            from utils.windows_session import process_session_id
            session_id = process_session_id()
        expected_path = os.path.normcase(os.path.abspath(executable)) if executable else None
        success = False

        for proc in psutil.process_iter(attrs=["pid", "name", "username"]):
            try:
                name = proc.info["name"]
                user = (proc.info["username"] or "").split("\\")[-1]  # 兼容 DOMAIN\\User
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

            # 精准匹配进程名并属于当前用户
            if name and target_process_name.lower() in name.lower() and user == current_user:
                try:
                    if session_id is not None and process_session_id(proc.pid) != session_id:
                        continue
                    if expected_path and os.path.normcase(proc.exe()) != expected_path:
                        continue
                    # psutil 会在 terminate / kill 前复核进程创建时间，避免 PID 复用。
                    proc.terminate()
                    try:
                        proc.wait(timeout=termination_timeout)
                    except psutil.TimeoutExpired:
                        # 超时直接kill
                        proc.kill()
                        proc.wait(timeout=3)

                    success = True

                except Exception:
                    continue

        return success

    def get_input_handler(self):
        from module.automation.input_base import background_enabled
        if background_enabled(self._config):
            from module.automation.background_input import BackgroundInput
            return BackgroundInput(self.logger, self.window_name, self.process_name,
                                   protect_mouse=self._config.get_value('background_mouse_protection', False))
        from module.automation.local_input import LocalInput
        return LocalInput(self.logger)

    def switch_to_game(self, force=False) -> bool:
        from module.automation.input_base import background_enabled
        if not force and background_enabled(self._config):
            # 后台模式不激活、不还原游戏窗口，只报告窗口当前能否后台操作；不阻塞也不抛出，图形界面也会调用。
            # 窗口存在但暂时不可用（例如被最小化）时由启动流程等待，不能当作游戏未运行而重新启动。
            from module.automation.windows_input import WindowsInputApi
            return WindowsInputApi().inspect(self.window_name, self.process_name)[1] is None
        return super().switch_to_game()

    def stop_game(self) -> bool:
        """终止游戏"""
        try:
            if in_desktop_twin():
                self.terminate_named_process(self.process_name, executable=self.game_path)
            else:
                self.terminate_named_process(self.process_name)
            # 终止后、关机/睡眠等系统操作之前恢复，避免退出时写回临时设置。
            restore_temporary_graphics(final=True)
            self.log_info(f"游戏终止：{self.process_name}")
            return True
        except Exception as e:
            self.log_error(f"终止游戏时发生错误：{e}")
            return False

    def get_window_handle(self):
        import win32gui  # 延迟导入，避免非 Windows 平台报错
        return win32gui.FindWindow(self.window_class, self.window_name)

    def copy(self, text):
        clipboard.copy(text)
