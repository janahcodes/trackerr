"""Docker's clock can lag after the computer sleeps; now must never be before the newest event."""
from datetime import datetime, timedelta, timezone

import clock
from features import ContextFeatureBuilder

NOW = datetime(2026, 12, 23, 16, 50, tzinfo=timezone.utc)


def test_now_is_at_least_the_newest_event():
    newest = NOW + timedelta(minutes=2)
    assert clock.not_before(NOW, [NOW - timedelta(hours=1), None, newest]) == newest
    assert clock.not_before(NOW, [NOW - timedelta(minutes=1)]) == NOW
    assert clock.not_before(NOW, []) == NOW


def test_a_late_clock_gives_the_same_features_as_a_right_one():
    right = NOW + timedelta(minutes=20)
    at = lambda s: int((right - timedelta(seconds=s)).timestamp() * 1000)
    events = [{"event_type": "TYPING_STOPPED", "timestamp": at(s), "data": {"keystrokeCount": 40}} for s in range(0, 600, 10)]
    b = ContextFeatureBuilder()
    late = clock.not_before(NOW, [b._get_ts(e) for e in events])      # 20 minutes behind
    assert b.build(events, now=late)["features"] == b.build(events, now=right)["features"]
