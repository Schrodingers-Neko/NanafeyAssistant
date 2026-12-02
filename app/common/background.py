"""Run work on the thread pool and get its answer back on the GUI thread.

Each job used to carry its own signal object, dropped once its answer arrived. The GUI thread could then
delete that object while the worker thread was still finishing `emit()`, which crashed now and then
(an access violation, more often with many jobs in flight). Here every answer goes through one signal
object that lives as long as the program, and each job's callback is looked up by a number.
"""
import itertools
import threading

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

_lock = threading.Lock()
_ids = itertools.count(1)
_waiting = {}       # id → done callback, until its answer arrives
_relay = None


class _Relay(QObject):
    done = Signal(int, object, object)


def _deliver(key, result, error):
    with _lock:
        done = _waiting.pop(key, None)
    if done is None:
        return
    try:
        done(result, error)
    except RuntimeError:
        pass    # Whatever asked for it (a dialog, a window) is gone already


def _relay_object():
    """Made on first use, which is on the GUI thread, so answers are delivered there."""
    global _relay
    if _relay is None:
        _relay = _Relay()
        _relay.done.connect(_deliver)
    return _relay


class _Job(QRunnable):
    def __init__(self, key, work, relay):
        super().__init__()
        self.key, self.work, self.relay = key, work, relay

    def run(self):
        try:
            result, error = self.work(), None
        except Exception as caught:  # The job must always report back; callers decide what to show.
            result, error = None, caught
        self.relay.done.emit(self.key, result, error)


def run(work, done):
    """Call work() on the pool; done(result, error) on the GUI thread afterwards. Call from the GUI thread."""
    relay = _relay_object()
    key = next(_ids)
    with _lock:
        _waiting[key] = done
    QThreadPool.globalInstance().start(_Job(key, work, relay))
    return key


def pending():
    """How many answers haven't arrived yet (for tests)."""
    with _lock:
        return len(_waiting)
