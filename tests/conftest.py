import gc
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

# 确保项目根目录在 Python 路径中
sys.path.insert(0, str(Path(__file__).parent.parent))

# Tests must not depend on Nanafey's real services, and utils/brand.py leaves the ones Nanafey lacks empty
# (which turns those features off). Tests exercise the features with example values, set before any
# module copies them at import time.
from utils import brand  # noqa: E402

brand.GITHUB_REPO = "example/NanafeyAssistant"
brand.GITHUB_API_MIRROR = "https://mirror.example.org/"
brand.HOMEPAGE_URL = "https://github.com/example/NanafeyAssistant"
brand.DOCS_URL = "https://docs.example.org/docs/#/assets/docs/"
brand.MIRRORCHYAN_RESOURCE = "NanafeyAssistant"

# Home fetches HoYoPlay content when the main window is built; tests must never reach the real API.
from module.hna import content as _home_content  # noqa: E402

_home_content.NETWORK_ENABLED = False
# Nothing in the tests may attach HNAUnlocker to (or end) a real game that happens to be running.
from module.hna import attach as _attach  # noqa: E402
from module.hna import process as _game_process  # noqa: E402

_attach.ENABLED = False
_game_process.LIVE = False

# Python collects reference cycles on whatever thread is allocating, background jobs included. A window or
# model a test dropped would then be destroyed off the GUI thread, its timers keep running, and a later test
# crashes with an access violation. As in the app (app.common.collector): no automatic collection, only on
# the main thread between tests, young objects after each test and everything every FULL_COLLECT_EVERY tests.
gc.disable()
FULL_COLLECT_EVERY = 50
_tests_run = 0


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    global _tests_run
    yield   # After teardown, once pytest has let go of the test's fixtures
    _tests_run += 1
    if _tests_run % FULL_COLLECT_EVERY == 0:
        gc.collect()
    else:
        gc.collect(0)


@pytest.hookimpl(trylast=True)
def pytest_configure(config):
    # Several modules import cfg and open log files during collection, before tmp_path fixtures run.
    from utils import paths
    if not os.environ.get("NANAFEY_DATA_DIR") and not os.environ.get(paths.SESSION_ENV):
        data = config._tmp_path_factory.mktemp("userdata")
        patch = pytest.MonkeyPatch()
        layout = paths.select(Path.cwd(), data)
        patch.setattr(paths, "_layout", layout)
        patch.setenv(paths.SESSION_ENV, layout.serialize())  # Child processes need the same isolated data.
        config.add_cleanup(patch.undo)


@pytest.fixture
def isolated_layout(tmp_path, monkeypatch):
    """Give one test its own desktop installation and userdata, independent of cwd."""
    from utils import paths
    layout = paths.select(tmp_path)
    monkeypatch.setattr(paths, "_layout", layout)
    return layout


@pytest.fixture(scope="session")
def compiled_locales():
    """供运行时测试读取的五种语言，从当前 .po 编译一次。"""
    from tools.i18n import LOCALES
    from tools.i18n.po import compile_po

    with TemporaryDirectory() as directory:
        root = Path(directory)
        for lang in LOCALES:
            compile_po(lang, root)
        yield root


def pytest_addoption(parser):
    parser.addoption(
        "--show-ui",
        action="store_true",
        default=False,
        help="测试时显示 UI 窗口，便于调试（默认不上屏）",
    )


@pytest.fixture(autouse=True)
def _quiet_ui(request, monkeypatch):
    """保留原生 Qt 布局、绘制和事件处理，只让顶层窗口不上屏。"""
    if request.config.getoption("--show-ui"):
        return

    try:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QWidget
    except ImportError:
        return

    original_show = QWidget.show

    def show_without_screen(widget, *args, **kwargs):
        if widget.isWindow():
            widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        return original_show(widget, *args, **kwargs)

    monkeypatch.setattr(QWidget, "show", show_without_screen)


MODAL_LIMIT_MS = 30_000


@pytest.fixture(autouse=True)
def _stuck_dialogs_fail(monkeypatch):
    """A modal dialog left waiting for a click nobody makes hung CI for six hours a run.

    Tests may run a real dialog and close it themselves. One still open after MODAL_LIMIT_MS is rejected,
    and the test fails naming it.
    """
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QDialog
    except ImportError:
        yield
        return
    original, stuck = QDialog.exec, []

    def exec_with_limit(dialog, *args, **kwargs):
        running = [True]

        def give_up():
            if running[0]:
                stuck.append(type(dialog).__name__)
                dialog.reject()
        QTimer.singleShot(MODAL_LIMIT_MS, dialog, give_up)
        try:
            return original(dialog, *args, **kwargs)
        finally:
            running[0] = False

    monkeypatch.setattr(QDialog, "exec", exec_with_limit)
    yield
    if stuck:
        pytest.fail(f"{', '.join(stuck)}.exec() waited {MODAL_LIMIT_MS // 1000} s for a click that never came; "
                    "close the dialog or patch its exec() in the test")


@pytest.fixture(autouse=True)
def _auto_close_windows(_quiet_ui):
    """每个测试结束后立刻关闭并销毁它打开的顶层窗口。

    GUI 测试仍会执行 show，只是默认不上屏；`deleteLater` 是延迟删除，在由
    `processEvents` 手动驱动的测试流程里可能一直得不到处理，导致窗口
    堆积到进程退出才一次性消失。这里在测试收尾时强制隐藏并立即销毁
    所有可见的顶层窗口（包括失败用例遗留的）。
    """
    yield
    try:
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is None:
            return
        closed = 0
        for widget in app.topLevelWidgets():
            try:
                if not widget.isVisible():
                    continue
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
                closed += 1
            except RuntimeError:
                continue  # C++ 对象可能已被销毁
        if closed:
            print(f"[auto-close] 测试收尾关闭 {closed} 个窗口")
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
    except Exception:
        pass
