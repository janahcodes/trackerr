import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

import trackerr_helper as h


def test_reads_the_app_name():
    assert h.parse_app_name('"LSDisplayName"="Notes"\n') == "Notes"
    assert h.parse_app_name("") == ""


def test_reads_idle_time_in_seconds():
    assert h.parse_idle('    |   "HIDIdleTime" = 4500000000\n') == 4.5
    assert h.parse_idle("nothing") == 0.0


def test_works_on_this_mac():
    assert isinstance(h.front_app(), str)
    assert h.idle_seconds() >= 0


def test_my_app_list():
    apps = h.parse_my_apps("# comment\nwork: Notes, Code\ndistraction: Messages\nother: Finder\n")
    assert apps == {"notes": "work", "code": "work", "messages": "distraction"}


def test_example_list_is_valid():
    assert h.parse_my_apps((h.HERE / "my_apps.example.txt").read_text())["notes"] == "work"
