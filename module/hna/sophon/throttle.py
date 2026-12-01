"""A download speed limit shared by every download thread (Settings → 游戏 → 游戏文件 → 下载限速).

`limited_get(bytes_per_second)` returns a drop-in for `requests.get` as the Sophon code calls it
(`get(url, params=None, timeout=...)` → an object with `status_code`, `content` and `json()`). It streams
the body and waits between blocks so all threads together stay under the limit. The wait is in short
steps, so a cancelled download stops promptly even at a low limit.
"""
import json
import threading
import time

BLOCK = 64 * 1024
STEP = 0.25          # Seconds per sleep while waiting for the bucket


class RateLimiter:
    """A token bucket: `rate` bytes per second, with at most one second's worth of burst."""

    def __init__(self, rate, *, clock=time.monotonic, sleep=time.sleep):
        self.rate = max(1, int(rate))
        self._clock, self._sleep = clock, sleep
        self._tokens = float(self.rate)
        self._stamp = clock()
        self._lock = threading.Lock()

    def take(self, amount, cancelled=lambda: False):
        """Wait until `amount` bytes may go. Returns False if cancelled while waiting."""
        amount = min(int(amount), self.rate)  # A block bigger than a second's worth still goes through.
        while True:
            with self._lock:
                now = self._clock()
                self._tokens = min(float(self.rate), self._tokens + (now - self._stamp) * self.rate)
                self._stamp = now
                if self._tokens >= amount:
                    self._tokens -= amount
                    return True
                wait = (amount - self._tokens) / self.rate
            if cancelled():
                return False
            self._sleep(min(wait, STEP))


class _Response:
    def __init__(self, status_code, content):
        self.status_code, self.content = status_code, content

    def json(self):
        return json.loads(self.content)


def limited_get(bytes_per_second, *, base=None, cancelled=lambda: False):
    """A `get` that keeps all downloads together under bytes_per_second."""
    limiter = RateLimiter(bytes_per_second)

    def get(url, params=None, timeout=None, **_ignored):
        session_get = base
        if session_get is None:
            import requests
            session_get = requests.get
        response = session_get(url, params=params, timeout=timeout, stream=True)
        try:
            blocks = []
            for block in response.iter_content(BLOCK):
                if not limiter.take(len(block), cancelled):
                    raise TimeoutError("download cancelled")
                blocks.append(block)
            return _Response(response.status_code, b"".join(blocks))
        finally:
            close = getattr(response, "close", None)
            if close is not None:
                close()

    get.limiter = limiter
    return get
