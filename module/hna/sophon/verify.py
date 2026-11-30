"""Compare the game folder with its expected state. Read-only: nothing on disk is changed.

The quick check compares sizes (seconds). The full check also hashes every file whose size matches
(minutes for ~17 GB), on a few threads, with progress and cancel. Results list each missing or
different file, and what it would cost to repair.
"""
from __future__ import annotations

import hashlib
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .local import Expected

BLOCK = 4 * 1024 * 1024


@dataclass(frozen=True)
class Problem:
    path: str
    kind: str              # "missing", "size" or "content"
    expected: Expected
    actual_size: int | None = None


@dataclass
class VerifyResult:
    checked: int = 0
    total: int = 0
    full: bool = False
    cancelled: bool = False
    problems: list = field(default_factory=list)

    @property
    def ok(self):
        return not self.problems and not self.cancelled and self.checked == self.total

    @property
    def repair_bytes(self):
        """Bytes of the files that would be replaced (an upper bound for the download)."""
        return sum(problem.expected.size for problem in self.problems)


def safe_path(folder, relative):
    """The file inside folder, or None if relative would point anywhere else."""
    root = os.path.realpath(folder)
    path = os.path.realpath(os.path.join(root, *relative.split("/")))
    return path if os.path.commonpath([root, path]) == root and path != root else None


def _md5(path, cancelled, add):
    digest = hashlib.md5()
    with open(path, "rb") as stream:
        while True:
            if cancelled():
                return None
            block = stream.read(BLOCK)
            if not block:
                return digest.hexdigest()
            digest.update(block)
            add(len(block))


def verify(folder, expected: dict, *, full=False, workers=4, progress=None,
           cancelled=lambda: False) -> VerifyResult:
    """Check every expected file. progress(done_bytes, total_bytes) is called from worker threads."""
    items = sorted(expected.values(), key=lambda item: item.path)
    result = VerifyResult(total=len(items), full=full)
    to_hash = []
    for item in items:
        if cancelled():
            result.cancelled = True
            return result
        path = safe_path(folder, item.path)
        if path is None:
            result.problems.append(Problem(item.path, "missing", item))
            result.checked += 1
            continue
        try:
            size = os.path.getsize(path)
        except OSError:
            result.problems.append(Problem(item.path, "missing", item))
            result.checked += 1
            continue
        if size != item.size:
            result.problems.append(Problem(item.path, "size", item, size))
            result.checked += 1
        elif full and item.md5:
            to_hash.append((item, path))
        else:
            result.checked += 1
    if not to_hash:
        return result

    total = sum(item.size for item, _ in to_hash)
    done = [0]
    lock = threading.Lock()

    def add(count):
        with lock:
            done[0] += count
            current = done[0]
        if progress is not None:
            progress(current, total)

    def check(job):
        item, path = job
        try:
            digest = _md5(path, cancelled, add)
        except OSError:
            return Problem(item.path, "missing", item), True
        if digest is None:
            return None, False
        return (None if digest == item.md5 else Problem(item.path, "content", item, item.size)), True

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for problem, finished in pool.map(check, to_hash):
            if finished:
                result.checked += 1
            if problem is not None:
                result.problems.append(problem)
    result.cancelled = cancelled() or result.checked < result.total
    result.problems.sort(key=lambda problem: problem.path)
    return result
