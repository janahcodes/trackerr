"""Activity timeline: one line per change of activity, using the real small text model."""
import activity

T0 = 1_700_000_000_000
S = 1000


def ev(t, kind, **data):
    return {"event_type": kind, "timestamp": T0 + t * S, "data": data, "url": data.get("url"),
            "page_title": data.get("title")}


def docs(t, n=1):
    return ev(t, "URL_CHANGED", url=f"https://docs.google.com/document/d/{n}", title="Speech recognition essay - Google Docs")


def test_writing_in_docs_and_word_is_one_activity():
    events = [docs(0), ev(5, "TYPING_STOPPED"), ev(60, "WINDOW_BLURRED"), ev(61, "DESKTOP_ACTIVITY", app="Microsoft Word", away=False),
              ev(120, "WINDOW_FOCUSED"), ev(125, "TYPING_STOPPED")]
    t = activity.timeline(events, {}, T0 + 130 * S)
    assert [x["activity"] for x in t] == ["Writing"], t


def test_shopping_is_named_by_activity_not_site():
    events = [docs(0), ev(10, "TYPING_STOPPED"),
              ev(100, "URL_CHANGED", url="https://www.amazon.com/dp/B0", title="Noise cancelling headphones: Amazon.com: Electronics")]
    t = activity.timeline(events, {}, T0 + 200 * S)
    assert [x["activity"] for x in t] == ["Writing", "Shopping"], t


def test_back_and_forth_for_the_same_task_is_one_line():
    events = [docs(0), ev(30, "URL_CHANGED", url="https://scholar.google.com/x", title="Deep speech recognition - Google Scholar"),
              ev(35, "URL_CHANGED", url="https://docs.google.com/document/d/1", title="Speech recognition essay - Google Docs"),
              ev(40, "TYPING_STOPPED")]
    t = activity.timeline(events, {}, T0 + 100 * S)
    assert [x["activity"] for x in t] == ["Writing"], t


def test_open_doc_without_typing_shows_a_pause():
    t = activity.timeline([docs(0), ev(10, "TYPING_STOPPED")], {}, T0 + 10 * S + 7 * 60 * S)
    assert t[-1]["activity"] == "Writing" and t[-1]["pausedMinutes"] == 7, t


def test_your_correction_wins():
    page = ev(0, "URL_CHANGED", url="https://www.youtube.com/watch?v=1", title="Lecture 4: HMMs for speech - YouTube")
    prefs = {"profileData": {"activityExamples": [{"text": "Lecture 4: HMMs for speech - YouTube · youtube.com", "activity": "Studying"}]}}
    assert activity.timeline([page], prefs, T0 + 60 * S)[0]["activity"] == "Studying"


def test_your_own_activity_list_is_used():
    prefs = {"profileData": {"activities": [{"name": "Essay", "description": "writing my essay"}, {"name": "Break", "description": "anything else"}]}}
    assert activity.timeline([docs(0)], prefs, T0 + 60 * S)[0]["activity"] == "Essay"


def test_times_sent_as_text_by_the_api():
    from datetime import datetime, timezone
    iso = lambda t: datetime.fromtimestamp((T0 + t * S) / 1000, timezone.utc).replace(tzinfo=None).isoformat()
    events = [{**docs(0), "timestamp": iso(0)}, {**ev(10, "TYPING_STOPPED"), "timestamp": iso(10)}]
    t = activity.timeline(events, {}, T0 + 10 * S + 3 * 60 * S)
    assert t[-1]["activity"] == "Writing" and t[-1]["pausedMinutes"] == 3, t
    assert activity.current_activity(events, {}, T0 + 60 * S) == "Writing"


def test_locked_screen_is_away_not_an_activity():
    events = [docs(0), ev(10, "TYPING_STOPPED"), ev(60, "WINDOW_BLURRED"), ev(61, "DESKTOP_ACTIVITY", app="loginwindow"),
              ev(700, "DESKTOP_ACTIVITY", app="Microsoft Word", away=False)]
    t = activity.timeline(events, {}, T0 + 800 * S)
    assert [x["activity"] for x in t] == ["Writing", "Away", "Writing"], t


def test_trackerr_and_chrome_pages_are_not_lines():
    events = [docs(0), ev(10, "TYPING_STOPPED"),
              ev(60, "TAB_SWITCHED", url="http://localhost:3000/", title="Trackerr"),
              ev(120, "TAB_SWITCHED", url="chrome://extensions/", title="Extensions"),
              ev(180, "URL_CHANGED", url="https://docs.google.com/document/d/1", title="Speech recognition essay - Google Docs")]
    t = activity.timeline(events, {}, T0 + 200 * S)
    assert [x["activity"] for x in t] == ["Writing"], t


def test_unsure_shows_the_app_name_not_a_guess():
    events = [ev(0, "DESKTOP_ACTIVITY", app="Finder", away=False)]
    t = activity.timeline(events, {}, T0 + 300 * S)
    assert t[0]["activity"] == "Finder" and t[0]["unsure"] and t[0]["pausedMinutes"] == 0, t


def test_every_event_the_timeline_reads_is_asked_for():
    """The timeline only fetches TIMELINE_EVENTS, so leaving out all other events must change nothing."""
    page = {"url": "https://docs.google.com/document/d/1", "title": "Speech recognition essay - Google Docs"}
    shop = {"url": "https://www.amazon.com/dp/B0", "title": "Noise cancelling headphones: Amazon.com: Electronics"}
    events = [ev(0, "URL_CHANGED", **page), ev(20, "TYPING_STOPPED"), ev(60, "WINDOW_BLURRED"),
              ev(61, "DESKTOP_ACTIVITY", app="Finder", away=False), ev(200, "DESKTOP_ACTIVITY", app="Finder", away=True),
              ev(400, "WINDOW_FOCUSED"), ev(420, "CLICK"), ev(500, "TAB_SWITCHED", **shop), ev(520, "SCROLL_EVENT")]
    noise = [ev(t, k, **page) for t in range(0, 900, 5) for k in ("HEARTBEAT", "MEDIA_PLAY", "IDLE_STATE_CHANGED")]
    everything = activity.timeline(events + noise, {}, T0 + 900 * S)
    asked_for = activity.timeline([e for e in events + noise if e["event_type"] in activity.TIMELINE_EVENTS], {}, T0 + 900 * S)
    assert asked_for == everything and len(everything) >= 3


def test_time_asleep_is_away_not_the_open_page():
    """Lid closed for two hours with the essay open: 20 minutes of writing before, 10 after."""
    M = 60 * S
    events = [docs(0)] + [ev(60 * m, "TYPING_STOPPED") for m in [*range(1, 21), *range(141, 151)]]
    asleep = [(T0 + 20 * M, T0 + 140 * M)]
    t = activity.timeline(events, {}, T0 + 150 * M, asleep)
    assert [(x["activity"], x["minutes"]) for x in t] == [("Writing", 20), ("Away", 120), ("Writing", 10)], t


def test_still_asleep_and_locked_before_sleep_stay_away():
    M = 60 * S
    t = activity.timeline([docs(0), ev(60, "TYPING_STOPPED")], {}, T0 + 90 * M, [(T0 + M, T0 + 90 * M)])
    assert [(x["activity"], x["minutes"]) for x in t] == [("Writing", 1), ("Away", 89)], t
    locked = [docs(0), ev(60, "DESKTOP_ACTIVITY", app="loginwindow"), ev(3600, "TAB_SWITCHED", url="https://www.amazon.com/dp/B0", title="Wireless headphones: Amazon.com: Electronics")]
    t = activity.timeline(locked, {}, T0 + 70 * M, [(T0 + M, T0 + 60 * M)])
    assert [x["activity"] for x in t] == ["Writing", "Away", "Shopping"], t
