"""The model that knows about your newest label is the one that stays."""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import take_turns


def test_a_slow_older_training_does_not_replace_a_newer_one():
    disk = {}
    older_started = threading.Event()

    def train(n, seconds):
        def run():
            if n == 39:
                older_started.set()
            time.sleep(seconds)
            disk.update(labels=n)
            return dict(disk)
        return run

    def go(n, seconds):
        take_turns.newest_wins("me", n, lambda: dict(disk), train(n, seconds))

    older = threading.Thread(target=go, args=(39, 0.2))
    newer = threading.Thread(target=go, args=(40, 0))
    older.start(); older_started.wait(); newer.start()
    older.join(); newer.join()
    assert disk["labels"] == 40


def test_an_older_training_that_arrives_late_is_skipped():
    ran = []
    out = take_turns.newest_wins("me", 39, lambda: {"labels": 40}, lambda: ran.append(1))
    assert out == {"labels": 40} and not ran


def test_the_same_number_of_labels_still_trains():
    assert take_turns.newest_wins("me", 40, lambda: {"labels": 40}, lambda: {"labels": 40, "new": True})["new"]
