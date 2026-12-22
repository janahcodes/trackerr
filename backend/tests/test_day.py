from datetime import datetime

from app.core.day import day_bounds, summarize, to_ms

M = 60_000


def test_day_bounds_use_the_local_day():
    start, end = day_bounds("2026-12-21", 300)      # New York in winter
    assert datetime.utcfromtimestamp(start / 1000) == datetime(2026, 12, 21, 5, 0)
    assert end - start == 24 * 60 * M


def test_minutes_add_up_by_activity_and_lines_are_clipped_to_the_day():
    start, end = 0, 100 * M
    sessions = [
        {"id": "a", "task": "essay", "timeline": [
            {"activity": "Writing", "start": -30 * M, "end": 20 * M, "example": "Essay - Google Docs"},   # 20 inside the day
            {"activity": "Shopping", "start": 20 * M, "end": 30 * M, "example": "Cart"},
            {"activity": "Away", "away": True, "start": 30 * M, "end": 40 * M}]},
        {"id": "b", "task": "reading", "timeline": [
            {"activity": "Writing", "start": 50 * M, "end": 60 * M},
            {"activity": "github.com", "unsure": True, "start": 60 * M, "end": 65 * M, "example": "github.com"},
            {"activity": "Reading", "start": 95 * M, "end": 130 * M}]},                                  # 5 inside
    ]
    r = summarize(sessions, start, end)
    got = {a["activity"]: a["minutes"] for a in r["activities"]}
    assert got == {"Writing": 30, "Shopping": 10, "Reading": 5, "Not named yet": 5, "Away": 10}
    assert [a["activity"] for a in r["activities"]][:3] == ["Writing", "Shopping", "Reading"]   # real activities first
    assert r["trackedMinutes"] == 50 and r["awayMinutes"] == 10
    assert r["sessions"][0]["minutes"] == {"Writing": 20, "Shopping": 10, "Away": 10}


def test_a_session_on_another_day_adds_nothing():
    r = summarize([{"id": "x", "timeline": [{"activity": "Writing", "start": 200 * M, "end": 210 * M}]}], 0, 100 * M)
    assert r["activities"] == [] and r["sessions"] == []


def test_database_times_are_utc():
    assert to_ms(datetime(1970, 1, 1, 0, 1)) == M and to_ms(None) is None


def test_paused_time_at_the_end_of_a_line_is_not_the_activity():
    r = summarize([{"id": "s", "timeline": [{"activity": "Shopping", "start": 0, "end": 35 * M, "pausedMinutes": 34}]}], 0, 100 * M)
    got = {a["activity"]: a["minutes"] for a in r["activities"]}
    assert got == {"Shopping": 1, "Paused": 34} and r["trackedMinutes"] == 1 and r["pausedMinutes"] == 34
