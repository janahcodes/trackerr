import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from features import ContextFeatureBuilder
from pipeline import numeric_features


def event(seconds_ago, kind, **data):
    when = datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)
    return {"event_type": kind, "timestamp": when.isoformat(), "url": None, "domain": None,
            "page_title": None, "data": data}


def test_newest_event_counts_even_when_the_api_sends_newest_first():
    newest_first = [event(5, "IDLE_STATE_CHANGED", state="active"),
                    event(60, "IDLE_STATE_CHANGED", state="idle")]
    features = ContextFeatureBuilder().build(newest_first, task="essay")["features"]
    assert features["is_idle"] == 0


def test_only_numbers_are_sent_to_the_model():
    assert numeric_features({"a": 1, "top_domain": "github.com", "b": float("nan")}) == {"a": 1.0}


def test_no_events_does_not_crash():
    assert "features" in ContextFeatureBuilder().build([], task="essay")
