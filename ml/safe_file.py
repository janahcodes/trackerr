"""Saves a file in one step. A reader sees the old file or the new one, never half of it, and a
crash while saving leaves the old one in place."""
import os
import tempfile
from typing import IO, Callable


def save(path: str, write: Callable[[IO[bytes]], None]):
    # Its own temporary name, because two trainings can finish at the same time.
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            write(f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
