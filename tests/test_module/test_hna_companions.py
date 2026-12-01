"""Programs that start with the game (module.hna.companions). No real program is started or closed."""
from types import SimpleNamespace

from module.hna import companions
from module.hna.companions import Companion, Started


class Config(dict):
    def get_value(self, key, default=None):
        return self.get(key, default)

    def set_value(self, key, value):
        self[key] = value


class Log:
    def __init__(self):
        self.lines = []

    def info(self, text):
        self.lines.append(text)

    warning = info


def test_load_keeps_good_entries_and_save_round_trips():
    config = Config(game_companions=[{"path": "C:/Tools/obs.exe", "close_with_game": True}, {"path": ""}, "x",
                                     {"path": "C:/Tools/voice.lnk", "enabled": False, "args": 5}])
    loaded = companions.load(config)
    assert loaded == (Companion("C:/Tools/obs.exe", True, True), Companion("C:/Tools/voice.lnk", False, False))
    assert loaded[0].closable and not loaded[1].closable and loaded[0].name == "obs"
    companions.save(config, loaded)
    assert companions.load(config) == loaded
    assert companions.load(Config(game_companions="not a list")) == ()


def test_start_opens_enabled_programs_that_are_not_running(tmp_path):
    exe, running, shortcut, off = (tmp_path / name for name in ("tool.exe", "busy.exe", "chat.lnk", "off.exe"))
    for path in (exe, running, shortcut, off):
        path.write_bytes(b"")
    launched, opened = [], []

    def popen(command, cwd=None, creationflags=0):
        launched.append((command, cwd))
        return SimpleNamespace(pid=4242)

    processes = [SimpleNamespace(info={"exe": str(running)})]
    items = [Companion(str(exe), args="--tray"), Companion(str(running)), Companion(str(shortcut)),
             Companion(str(off), enabled=False), Companion(str(tmp_path / "missing.exe"))]
    log = Log()
    started = companions.start(items, popen=popen, open_file=opened.append, process_iter=lambda attrs: processes, log=log)
    assert launched == [([str(exe), "--tray"], str(tmp_path))] and opened == [str(shortcut)]
    assert [(s.companion.name, s.pid) for s in started] == [("tool", 4242), ("chat", None)]
    assert any("已在运行" in line for line in log.lines) and any("找不到程序" in line for line in log.lines)


def test_stop_closes_only_what_it_started_and_marked_to_close(tmp_path):
    exe = str(tmp_path / "tool.exe")
    closed = []

    class Process:
        def __init__(self, pid):
            self.pid = pid

        def is_running(self):
            return True

        def exe(self):
            return exe if self.pid == 1 else str(tmp_path / "other.exe")  # PID 2 was reused by another program.

        def terminate(self):
            closed.append(self.pid)

        def wait(self, timeout):
            return 0

    started = [Started(Companion(exe, close_with_game=True), 1), Started(Companion(exe, close_with_game=True), 2),
               Started(Companion(exe, close_with_game=False), 3), Started(Companion(exe, close_with_game=True), None)]
    assert companions.stop(started, process_cls=Process, log=Log()) == ["tool"] and closed == [1]
