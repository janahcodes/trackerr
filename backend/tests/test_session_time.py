"""Start and end of a session when the server's clock is behind, or when nobody pressed Stop."""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.core.session_time import SILENCE, end_time, start_time

NOW = datetime(2026, 12, 24, 13, 0)
MIN = timedelta(minutes=1)


def ms(t):
    return int(t.replace(tzinfo=timezone.utc).timestamp() * 1000)


def test_a_session_starts_by_the_browsers_clock():
    assert start_time(NOW, ms(NOW + 3 * MIN)) == NOW + 3 * MIN
    assert start_time(NOW, None) == NOW


def test_a_clock_that_makes_no_sense_is_ignored():
    for bad in (0, -1, 10**30, ms(NOW + timedelta(days=2))):
        assert start_time(NOW, bad) == NOW


def test_a_session_never_ends_before_its_newest_event_or_its_start():
    assert end_time(NOW, NOW - 60 * MIN, NOW + 2 * MIN) == NOW + 2 * MIN
    assert end_time(NOW, NOW + 2 * MIN, None) == NOW + 2 * MIN
    assert end_time(NOW, None, None) == NOW


def test_a_forgotten_session_ends_when_it_went_quiet():
    started, last = NOW - 600 * MIN, NOW - 540 * MIN
    assert end_time(NOW, started, last, forgotten=True) == last
    assert end_time(NOW, started, NOW - MIN, forgotten=True) == NOW     # still going: ends now
    assert end_time(NOW, started, last) == NOW                          # Stop was pressed: ends now


def test_the_day_view_uses_the_same_silence():
    source = (Path(__file__).parents[2] / "context_builder" / "activity.py").read_text()
    assert int(re.search(r"^SILENCE_S = (\d+)", source, re.M).group(1)) == SILENCE.total_seconds()
