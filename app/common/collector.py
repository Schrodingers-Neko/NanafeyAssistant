"""Python's cycle collector, run on the GUI thread only.

Left alone, Python collects reference cycles on whichever thread happens to be allocating at the time:
background jobs (app.common.background), the captcha page's server (module.hoyo.captcha) and so on. A Qt
object that only Python still holds (a window, a dialog or a model without a parent) is then destroyed on
that thread. Qt can't stop its running timers from there, the next tick goes to freed memory, and the
program ends with an access violation, now and then, long after the object was dropped.

So automatic collection is off and a timer on the GUI thread collects instead: the young generation once it
has grown past Python's usual threshold, everything every half minute.
"""
import gc

from PySide6.QtCore import QObject, QTimer

CHECK_MS = 500
FULL_EVERY = 60     # Checks between full collections: 30 seconds


class GuiThreadCollector(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._checks = 0
        self.timer = QTimer(self)
        self.timer.setInterval(CHECK_MS)
        self.timer.timeout.connect(self.check)
        self.timer.start()

    def check(self):
        self._checks += 1
        if self._checks >= FULL_EVERY:
            self._checks = 0
            gc.collect()
        elif gc.get_count()[0] > gc.get_threshold()[0]:
            gc.collect(0)


def install(app):
    """Turn automatic collection off and collect on the GUI thread instead. Call it on that thread."""
    gc.disable()
    collector = GuiThreadCollector(app)
    app._guiThreadCollector = collector  # Keep the Python side alive as long as the app
    return collector
