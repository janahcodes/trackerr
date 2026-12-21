import json
import struct
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parents[1]
sys.path.insert(0, str(HERE))

import trackerr_host as h


def test_reads_the_app_name_and_idle_time():
    assert h.parse_app_name('"LSDisplayName"="Pages"\n') == "Pages"
    assert h.parse_idle('  "HIDIdleTime" = 4500000000\n') == 4.5


def test_sends_only_when_something_changes():
    w = h.Watcher()
    assert w.update("Pages", 1, 0)[0]["app"] == "Pages"   # first look
    assert w.update("Pages", 2, 1) == []                   # nothing new: nothing sent
    assert w.update("Messages", 1, 2)[0]["app"] == "Messages"
    went = w.update("Messages", 200, 200)
    assert went[0]["away"] is True
    back = w.update("Messages", 1, 300)
    assert [m["type"] for m in back] == ["app", "back"]


def test_talks_like_chrome_expects_and_stops_when_chrome_disconnects():
    p = subprocess.Popen([sys.executable, str(HERE / "trackerr_host.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    size = struct.unpack("<I", p.stdout.read(4))[0]
    first = json.loads(p.stdout.read(size))
    assert first["type"] == "app" and isinstance(first["app"], str)
    p.stdin.close()  # what Chrome does when you come back to Chrome
    assert p.wait(timeout=5) == 0
