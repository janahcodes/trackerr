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


def desktop(seconds_ago, app, idle):
    e = event(seconds_ago, "DESKTOP_ACTIVITY")
    e["data"] = {"app": app, "idleSeconds": idle}
    return e


def build(events):
    return ContextFeatureBuilder().build(events, task="speech recognition essay")["features"]


def test_working_in_notes_counts_as_work():
    f = build([event(90, "URL_CHANGED"), desktop(5, "Notes", 2)])
    assert f["desktop_work_app"] == 1 and f["desktop_away"] == 0 and f["desktop_in_browser"] == 0


def test_long_idle_or_locked_screen_is_away():
    assert build([desktop(5, "Notes", 400)])["desktop_away"] == 1
    assert build([desktop(5, "loginwindow", 0)])["desktop_away"] == 1


def test_old_helper_report_is_ignored():
    assert build([desktop(100, "Notes", 1)])["desktop_active"] == 0


def test_without_the_helper_nothing_changes():
    f = build([event(5, "URL_CHANGED")])
    assert f["desktop_active"] == 0


def test_rules_for_apps():
    from pipeline import desktop_intent
    assert desktop_intent(build([desktop(5, "Notes", 3)]))["intent"] == "working"
    assert desktop_intent(build([desktop(5, "Messages", 3)]))["intent"] == "browsing"
    assert desktop_intent(build([desktop(5, "Notes", 300)]))["intent"] == "away"
    assert desktop_intent(build([desktop(5, "Google Chrome", 3)])) is None
    assert desktop_intent(build([desktop(5, "loginwindow", 0)]))["explanation"] == "Screen is locked"


def test_my_own_app_list_wins():
    e = desktop(5, "Some Study App", 2)
    e["data"]["category"] = "work"
    assert build([e])["desktop_work_app"] == 1
    e["data"]["category"] = "distraction"
    assert build([e])["desktop_distraction_app"] == 1
