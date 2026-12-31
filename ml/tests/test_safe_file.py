"""Your own model must never be read half-written."""
import os
import pickle
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import safe_file


def test_a_reader_during_a_save_still_gets_the_old_model(tmp_path):
    path = str(tmp_path / "me.pkl")
    safe_file.save(path, lambda f: pickle.dump("old", f))

    def slow_write(f):
        data = pickle.dumps("new" * 1000)
        f.write(data[:100]); f.flush()
        assert pickle.load(open(path, "rb")) == "old"     # someone asks for a score right now
        f.write(data[100:])

    safe_file.save(path, slow_write)
    assert pickle.load(open(path, "rb")) == "new" * 1000


def test_a_crash_while_saving_keeps_the_old_model_and_leaves_no_rubbish(tmp_path):
    path = str(tmp_path / "me.pkl")
    safe_file.save(path, lambda f: f.write(b"old"))

    def crash(f):
        f.write(b"ne")
        raise OSError("disk full")

    with pytest.raises(OSError):
        safe_file.save(path, crash)
    assert open(path, "rb").read() == b"old" and os.listdir(tmp_path) == ["me.pkl"]
