"""Reference cycles are collected on the GUI thread only (app.common.collector)."""
import gc
import threading
import weakref

from PySide6.QtCore import QObject

from app.common import collector


class _Cycle(QObject):
    def __init__(self):
        super().__init__()
        self.me = self      # Only the cycle collector can free it


def test_install_turns_automatic_collection_off_and_starts_the_timer(qapp, monkeypatch):
    disabled = []
    monkeypatch.setattr(gc, "disable", lambda: disabled.append(True))
    made = collector.install(qapp)
    try:
        assert disabled and made.timer.isActive() and made.parent() is qapp
    finally:
        made.timer.stop()
        made.setParent(None)


def test_a_qt_object_dropped_in_a_cycle_is_freed_on_the_gui_thread_not_by_a_worker(qapp, monkeypatch):
    monkeypatch.setattr(collector, "FULL_EVERY", 1)
    made = collector.GuiThreadCollector()
    made.timer.stop()
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        dropped = weakref.ref(_Cycle())
        assert dropped() is not None

        def allocate():     # Far past every threshold: with automatic collection on, this would collect
            junk = [[i] for i in range(gc.get_threshold()[0] * 20)]
            del junk
        worker = threading.Thread(target=allocate)
        worker.start()
        worker.join()
        assert dropped() is not None
        made.check()
        assert dropped() is None
    finally:
        if was_enabled:
            gc.enable()
