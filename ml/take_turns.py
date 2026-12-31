"""Every label starts a training, so two for the same person can overlap. They take turns, and one
with fewer labels never replaces one with more: otherwise your latest label could be lost."""
import threading
from collections import defaultdict
from typing import Callable

_locks = defaultdict(threading.Lock)
_guard = threading.Lock()


def newest_wins(person: str, labels: int, saved: Callable[[], dict], train: Callable[[], dict]) -> dict:
    """saved() gives the status on disk ({"labels": n, ...}); train() makes and saves a new one."""
    with _guard:
        lock = _locks[person]
    with lock:
        now = saved()
        return now if now.get("labels", 0) > labels else train()
