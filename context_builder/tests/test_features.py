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


MY_APPS = {"profileData": {"workApps": ["Notes"], "distractionApps": ["Messages"]}}


def build(events, prefs=MY_APPS):
    return ContextFeatureBuilder().build(events, task="speech recognition essay", preferences=prefs)["features"]


def test_working_in_notes_counts_as_work():
    f = build([event(90, "URL_CHANGED"), desktop(5, "Notes", 2)])
    assert f["desktop_work_app"] == 1 and f["desktop_away"] == 0 and f["desktop_in_browser"] == 0


def test_long_idle_or_locked_screen_is_away():
    assert build([desktop(5, "Notes", 400)])["desktop_away"] == 1
    assert build([desktop(5, "loginwindow", 0)])["desktop_away"] == 1


def test_report_lasts_until_back_in_chrome():
    # The helper only sends when something changes, so a 10-minute-old report is still true...
    assert build([desktop(600, "Notes", 1)])["desktop_work_app"] == 1
    # ...until Chrome is in front again.
    assert build([desktop(600, "Notes", 1), event(30, "WINDOW_FOCUSED")])["desktop_active"] == 0


def test_no_app_is_built_in():
    f = build([desktop(5, "Notes", 2)], prefs={})
    assert f["desktop_work_app"] == 0 and f["desktop_distraction_app"] == 0


def test_app_names_ignore_case():
    assert build([desktop(5, "notes", 2)])["desktop_work_app"] == 1


def test_away_keeps_counting():
    e = desktop(120, "Notes", 200)
    e["data"]["away"] = True
    assert build([e])["desktop_idle_s"] >= 310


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


def test_unknown_app_asks_you_to_choose():
    from pipeline import desktop_intent
    r = desktop_intent(build([desktop(5, "Some Study App", 2)]))
    assert r["intent"] == "elsewhere" and "Some Study App" in r["explanation"]


def ping(seconds_ago, focused):
    e = event(seconds_ago, "HEARTBEAT")
    e["data"] = {"activeUrl": "http://localhost:3000/", "windowFocused": focused}
    return e


def chrome(seconds_ago, kind):
    return event(seconds_ago, kind)


def test_background_pings_are_not_activity():
    # Jana's session: Chrome lost focus 6 minutes ago, then only pings and silence.
    events = [chrome(400, "WINDOW_BLURRED")] + [ping(s, False) for s in range(5, 400, 5)]
    events += [event(s, "EXTENDED_INACTIVITY") for s in range(30, 400, 30)]
    f = build(events)
    assert f["chrome_focused"] == 0 and f["outside_chrome_s"] >= 390
    assert f["unique_domains"] == 0  # the dashboard tab in the background does not count


def test_outside_chrome_without_helper_is_unknown_not_working():
    from pipeline import desktop_intent
    events = [chrome(400, "WINDOW_BLURRED")] + [ping(s, False) for s in range(5, 400, 5)]
    assert desktop_intent(build(events))["intent"] == "elsewhere"


def test_old_idle_signal_still_counts():
    from pipeline import desktop_intent
    events = [chrome(500, "WINDOW_FOCUSED"), event(400, "IDLE_STATE_CHANGED", state="idle")]
    events += [ping(s, True) for s in range(5, 400, 5)]
    f = build(events)
    assert f["is_idle"] == 1 and f["system_idle_s"] >= 450
    assert desktop_intent(f)["intent"] == "away"


def test_reading_in_chrome_still_works():
    from pipeline import desktop_intent
    events = [chrome(100, "WINDOW_FOCUSED"), event(90, "URL_CHANGED")] + [ping(s, True) for s in range(5, 90, 5)]
    f = build(events)
    assert f["chrome_focused"] == 1 and desktop_intent(f) is None


def test_task_match_alignment_is_not_fooled_by_the_task_in_the_text():
    import asyncio, pipeline, task_match
    off = {"task_match_mean": task_match.CUT - 0.15, "on_task_page_ratio": 0.0, "off_task_page_ratio": 1.0}
    on = {"task_match_mean": task_match.CUT + 0.15, "on_task_page_ratio": 1.0, "off_task_page_ratio": 0.0}
    text = "Task: speech recognition essay | Pages: r/funny - hot posts"
    assert asyncio.run(pipeline.run_embedding_similarity(text, "speech recognition essay", off)) < 0.1
    assert asyncio.run(pipeline.run_embedding_similarity(text, "speech recognition essay", on)) > 0.9
    assert asyncio.run(pipeline.run_embedding_similarity(text, "essay", {"task_match_mean": 0.5})) == 0.5
