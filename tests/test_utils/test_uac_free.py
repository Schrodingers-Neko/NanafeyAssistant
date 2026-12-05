# coding:utf-8
"""utils/uac_free.py 测试：开关状态判断、注册参数、通过计划任务启动并按运行记录跟踪（mock 计划任务接口）。"""
import json
import os
import sys
from unittest.mock import Mock

import pytest

import utils.schedule as schedule
from utils import runs, uac_free
from utils.pause import CONTROL_FILE_ENV


@pytest.fixture
def workdir(tmp_path, isolated_layout, monkeypatch):
    monkeypatch.chdir(tmp_path)
    saved = os.environ.pop(CONTROL_FILE_ENV, None)
    yield tmp_path
    os.environ.pop(CONTROL_FILE_ENV, None)
    if saved is not None:
        os.environ[CONTROL_FILE_ENV] = saved


@pytest.fixture
def fake_task(monkeypatch):
    """假的计划任务：任务名 → get_task_info 返回的信息（没有的表示不存在）"""
    # 状态判断与宿主平台无关：显式走 Windows 分支，保证非 Windows 平台也能测到
    monkeypatch.setattr(uac_free, "IS_WINDOWS", True)
    holder = {}
    monkeypatch.setattr(schedule, "get_task_info", lambda name: holder.get(name))
    return holder


@pytest.fixture
def logged(monkeypatch):
    """替换 module.logger：失败时写的日志（在临时工作目录里读不到配置）"""
    from types import SimpleNamespace
    log = Mock()
    monkeypatch.setitem(sys.modules, "module.logger", SimpleNamespace(log=log))
    return log


def _info_for_this_install(action=None, **fields):
    program, arguments = action or uac_free.task_action()
    info = {"enabled": True, "path": program, "arguments": arguments, "working_dir": os.getcwd(), "last_result": 0}
    info.update(fields)
    return info


def _write_record(run_id, **fields):
    os.makedirs(runs.runs_dir(), exist_ok=True)
    record = {"run_id": run_id, "status": runs.STATUS_RUNNING, "exit_code": None, "pid": os.getpid(),
              "pid_create_time": runs.process_create_time(os.getpid())}
    record.update(fields)
    with open(runs.run_file(run_id, ".json"), "w", encoding="utf-8") as f:
        json.dump(record, f)


class TestTaskAction:
    def test_source_mode_runs_main_py(self, workdir):
        program, arguments = uac_free.task_action()
        assert program == sys.executable
        assert arguments.endswith(uac_free.ARGS_PLACEHOLDER)
        assert os.path.abspath("main.py") in arguments

    def test_frozen_mode_runs_assistant_exe(self, tmp_path, monkeypatch):
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "executable", str(tmp_path / "Nanafey Launcher.exe"))
        # 图形界面（Launcher）与 nanafey.exe 在同一目录，得到同一个管理员进程
        assert uac_free.task_action() == (str(tmp_path / "Nanafey Assistant.exe"), uac_free.ARGS_PLACEHOLDER)


class TestState:
    def test_off_when_task_missing(self, workdir, fake_task):
        assert uac_free.state() == (uac_free.STATE_OFF, None)
        assert uac_free.is_enabled() is False

    def test_on_for_this_install(self, workdir, fake_task):
        fake_task[uac_free.TASK_NAME] = _info_for_this_install()
        assert uac_free.state()[0] == uac_free.STATE_ON
        assert uac_free.is_enabled() is True

    def test_path_compare_ignores_case(self, workdir, fake_task):
        info = _info_for_this_install()
        fake_task[uac_free.TASK_NAME] = dict(info, path=info["path"].upper(), arguments=info["arguments"].upper())
        assert uac_free.state()[0] == uac_free.STATE_ON

    def test_other_install(self, workdir, fake_task):
        fake_task[uac_free.TASK_NAME] = _info_for_this_install(path="D:\\Other\\Nanafey Assistant.exe")
        state, info = uac_free.state()
        assert state == uac_free.STATE_OTHER and info["path"] == "D:\\Other\\Nanafey Assistant.exe"

    def test_disabled(self, workdir, fake_task):
        fake_task[uac_free.TASK_NAME] = _info_for_this_install(enabled=False)
        assert uac_free.state()[0] == uac_free.STATE_DISABLED

    def test_read_failure_counts_as_off(self, workdir, fake_task, monkeypatch):
        def broken(name):
            raise OSError("服务不可用")

        monkeypatch.setattr(schedule, "get_task_info", broken)
        assert uac_free.state() == (uac_free.STATE_OFF, None)

    def test_non_windows(self, monkeypatch):
        monkeypatch.setattr(uac_free, "IS_WINDOWS", False)
        assert uac_free.state() == (uac_free.STATE_OFF, None)
        assert uac_free.enable() is False
        assert uac_free.disable() is False


class TestEnableDisable:
    def test_enable_registers_both_tasks(self, workdir, fake_task, monkeypatch):
        created = {}
        user_sid = "S-1-5-21-1-2-3-1001"

        def _create(**kwargs):
            created[kwargs["task_name"]] = kwargs
            action = (kwargs["program_path"], kwargs["program_args"])
            fake_task[kwargs["task_name"]] = _info_for_this_install(action)

        (workdir / "app.py").write_text("")
        monkeypatch.setattr(schedule, "create_on_demand_task", _create)
        monkeypatch.setattr(uac_free, "current_user_sid", lambda: user_sid)
        assert uac_free.enable() is True
        assert set(created) == {uac_free.TASK_NAME, uac_free.LAUNCHER_TASK_NAME}
        for task_name, action in ((uac_free.TASK_NAME, uac_free.task_action()),
                                  (uac_free.LAUNCHER_TASK_NAME, uac_free.launcher_task_action())):
            task = created[task_name]
            assert (task["program_path"], task["program_args"]) == action
            assert task["working_dir"] == os.getcwd()
            assert task["user_sid"] == user_sid
            assert task["sddl"] == uac_free.task_sddl(user_sid)
        assert uac_free.shortcuts_skip_uac() is True

    def test_half_enabled_is_rolled_back(self, workdir, fake_task, monkeypatch, logged):
        def _create(**kwargs):
            if kwargs["task_name"] == uac_free.LAUNCHER_TASK_NAME:
                raise OSError("拒绝访问")
            fake_task[kwargs["task_name"]] = _info_for_this_install()

        deleted = []

        def _delete(name):
            deleted.append(name)
            fake_task.pop(name, None)

        monkeypatch.setattr(schedule, "create_on_demand_task", _create)
        monkeypatch.setattr(schedule, "delete_task", _delete)
        monkeypatch.setattr(uac_free, "current_user_sid", lambda: "S-1-5-21-1")
        assert uac_free.enable() is False
        assert deleted == [uac_free.TASK_NAME] and fake_task == {}

    def test_enable_requires_worker_program(self, tmp_path, fake_task, monkeypatch):
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "executable", str(tmp_path / "Nanafey Launcher.exe"))
        monkeypatch.setattr(schedule, "create_on_demand_task", lambda **kwargs: pytest.fail("不应注册"))
        assert uac_free.enable() is False

    def test_disable_deletes_both_tasks(self, workdir, fake_task, monkeypatch):
        fake_task[uac_free.TASK_NAME] = _info_for_this_install()
        fake_task[uac_free.LAUNCHER_TASK_NAME] = _info_for_this_install(uac_free.launcher_task_action())
        deleted = []

        def _delete(name):
            deleted.append(name)
            fake_task.pop(name)

        monkeypatch.setattr(schedule, "delete_task", _delete)
        assert uac_free.disable() is True
        assert sorted(deleted) == sorted([uac_free.TASK_NAME, uac_free.LAUNCHER_TASK_NAME])

    def test_disable_without_the_launcher_task(self, workdir, fake_task, monkeypatch):
        # 在加入快捷方式免 UAC 之前开启的：只有一个任务
        fake_task[uac_free.TASK_NAME] = _info_for_this_install()
        deleted = []
        monkeypatch.setattr(schedule, "delete_task", lambda name: (deleted.append(name), fake_task.pop(name)))
        assert uac_free.disable() is True
        assert deleted == [uac_free.TASK_NAME]

    def test_sddl_lets_user_read_and_run_only(self):
        sddl = uac_free.task_sddl("S-1-5-21-1-2-3-1001")
        assert sddl.startswith("D:P")
        assert "(A;;FRFX;;;S-1-5-21-1-2-3-1001)" in sddl
        assert "(A;;FA;;;SY)" in sddl and "(A;;FA;;;BA)" in sddl


class TestLauncherTask:
    def test_source_mode_runs_app_py_without_a_console(self, workdir):
        program, arguments = uac_free.launcher_task_action()
        windowed = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "pythonw.exe")
        assert program == (windowed if os.path.isfile(windowed) else sys.executable)
        assert os.path.abspath("app.py") in arguments and arguments.endswith(uac_free.ARGS_PLACEHOLDER)

    def test_frozen_mode_runs_the_launcher(self, tmp_path, monkeypatch):
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "executable", str(tmp_path / "Nanafey Shortcut.exe"))
        # 快捷方式的启动程序和启动器在同一目录，算出的任务与图形界面注册的一致
        assert uac_free.launcher_task_action() == (str(tmp_path / "Nanafey Launcher.exe"), uac_free.ARGS_PLACEHOLDER)

    def test_shortcuts_skip_uac_only_with_both_tasks(self, workdir, fake_task):
        assert uac_free.shortcuts_skip_uac() is False
        fake_task[uac_free.TASK_NAME] = _info_for_this_install()
        assert uac_free.shortcuts_skip_uac() is False
        fake_task[uac_free.LAUNCHER_TASK_NAME] = _info_for_this_install(uac_free.launcher_task_action())
        assert uac_free.shortcuts_skip_uac() is True
        fake_task[uac_free.LAUNCHER_TASK_NAME]["enabled"] = False
        assert uac_free.shortcuts_skip_uac() is False


class TestSyncLauncherTask:
    @pytest.fixture
    def created(self, fake_task, monkeypatch):
        names = []

        def _create(**kwargs):
            names.append(kwargs["task_name"])
            fake_task[kwargs["task_name"]] = _info_for_this_install((kwargs["program_path"], kwargs["program_args"]))

        monkeypatch.setattr(schedule, "create_on_demand_task", _create)
        monkeypatch.setattr(uac_free, "current_user_sid", lambda: "S-1-5-21-1")
        return names

    def test_adds_the_launcher_task_for_earlier_users(self, workdir, fake_task, created, logged):
        (workdir / "app.py").write_text("")
        fake_task[uac_free.TASK_NAME] = _info_for_this_install()
        assert uac_free.sync_launcher_task() is True
        assert created == [uac_free.LAUNCHER_TASK_NAME] and uac_free.shortcuts_skip_uac()
        assert uac_free.sync_launcher_task() is False  # 已经有了就不再注册

    def test_repoints_a_launcher_task_of_another_install(self, workdir, fake_task, created, logged):
        (workdir / "app.py").write_text("")
        fake_task[uac_free.TASK_NAME] = _info_for_this_install()
        fake_task[uac_free.LAUNCHER_TASK_NAME] = _info_for_this_install(("D:\\Old\\Nanafey Launcher.exe", "$(Arg0)"))
        assert uac_free.sync_launcher_task() is True and uac_free.shortcuts_skip_uac()

    def test_nothing_when_uac_free_is_off(self, workdir, fake_task, created):
        assert uac_free.sync_launcher_task() is False and created == []

    def test_leaves_a_disabled_launcher_task_alone(self, workdir, fake_task, created):
        fake_task[uac_free.TASK_NAME] = _info_for_this_install()
        fake_task[uac_free.LAUNCHER_TASK_NAME] = _info_for_this_install(uac_free.launcher_task_action(), enabled=False)
        assert uac_free.sync_launcher_task() is False and created == []

    def test_failure_is_logged_not_raised(self, workdir, fake_task, monkeypatch, logged):
        fake_task[uac_free.TASK_NAME] = _info_for_this_install()

        def broken(**kwargs):
            raise OSError("拒绝访问")
        (workdir / "app.py").write_text("")
        monkeypatch.setattr(schedule, "create_on_demand_task", broken)
        monkeypatch.setattr(uac_free, "current_user_sid", lambda: "S-1-5-21-1")
        assert uac_free.sync_launcher_task() is False
        assert "拒绝访问" in logged.warning.call_args[0][0]


class _FakeComError(Exception):
    def __init__(self, hresult, strerror, excepinfo=None):
        super().__init__(hresult, strerror, excepinfo, None)
        self.hresult = hresult
        self.strerror = strerror
        self.excepinfo = excepinfo


class TestLaunch:
    def test_runs_task_with_args_and_waits_for_record(self, workdir, monkeypatch):
        run_id = "20261101-120000-abcd"
        calls = []

        def _run(name, params):
            calls.append((name, params))
            _write_record(run_id)  # 管理员进程启动后先写运行记录

        monkeypatch.setattr(schedule, "run_task", _run)
        process = uac_free.launch(["--workflow-name", "我的 流程", "--run-id", run_id], run_id, timeout=2)
        assert calls == [(uac_free.TASK_NAME, f'--workflow-name "我的 流程" --run-id {run_id}')]
        assert process.pid == os.getpid()
        assert process.poll(0) is None  # 进程仍在、记录为运行中

    def test_trigger_failure(self, workdir, monkeypatch):
        def _run(name, params):
            raise _FakeComError(-2147352567, "发生意外。", (0, None, "任务被禁用。", None, 0, -2147216602))

        monkeypatch.setattr(schedule, "run_task", _run)
        with pytest.raises(uac_free.LaunchError) as excinfo:
            uac_free.launch(["daily"], "20261101-120000-abcd", timeout=1)
        assert "任务被禁用。（0x80041326）" in str(excinfo.value)

    def test_timeout_reports_last_result(self, workdir, monkeypatch):
        monkeypatch.setattr(schedule, "run_task", lambda name, params: None)
        monkeypatch.setattr(schedule, "get_task_info", lambda name: {"last_result": -2147024894})
        clock = Mock()
        clock.monotonic.side_effect = (10.0, 10.0, 10.31)
        monkeypatch.setattr(uac_free, "time", clock)
        with pytest.raises(uac_free.LaunchError) as excinfo:
            uac_free.launch(["daily"], "20261101-120000-abcd", timeout=0.3, poll_interval=0.05)
        clock.sleep.assert_called_once_with(0.05)
        assert "0.3 秒内任务没有开始运行" in str(excinfo.value)
        assert "0x80070002" in str(excinfo.value)


class TestTaskRun:
    def test_poll_returns_record_exit_code(self, workdir):
        run_id = "20261101-120000-abcd"
        _write_record(run_id)
        process = uac_free.TaskRun(runs.load_run(run_id))
        assert process.poll(0.05) is None
        _write_record(run_id, status=runs.STATUS_FAILED, exit_code=4)
        assert process.poll(0) == 4

    def test_dead_worker_counts_as_failure(self, workdir):
        run_id = "20261101-120000-abcd"
        _write_record(run_id, pid=999999999, pid_create_time=None)
        assert uac_free.TaskRun(runs.load_run(run_id)).poll(0) == runs.EXIT_FAILED
