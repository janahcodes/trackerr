"""Signals over 1, 5, 15 and 60 minutes."""
from datetime import datetime, timedelta, timezone

from features import ContextFeatureBuilder

NOW = datetime(2026, 12, 21, 20, 0, tzinfo=timezone.utc)
B = ContextFeatureBuilder()


def ev(minutes_ago, kind, **data):
    t = NOW - timedelta(minutes=minutes_ago)
    return {"event_type": kind, "timestamp": int(t.timestamp() * 1000), "data": data, "url": data.get("url")}


def test_a_burst_of_tab_switching_shows_in_the_short_window_and_the_change():
    calm = [ev(m, "TYPING_STOPPED", keystrokeCount=60) for m in range(59, 2, -1)]
    burst = [ev(0.1 * i, "TAB_SWITCHED", url=f"https://site{i}.com") for i in range(10)]
    f = B.window_features(calm + burst, NOW)
    assert f["tab_switches_per_min_1m"] == 10
    assert f["tab_switches_per_min_60m"] < 0.3
    assert f["tab_switches_per_min_change"] > 9
    assert f["keystrokes_per_min_1m"] == 0 and f["keystrokes_per_min_60m"] > 50
    assert f["unique_domains_1m"] == 10 and f["domain_switches_1m"] == 9


def test_slow_drift_is_seen_in_the_long_window_only():
    work = [ev(m, "TYPING_STOPPED", keystrokeCount=80) for m in range(55, 20, -1)]
    then_quiet = [ev(m, "SCROLL_EVENT", scrollPercent=10) for m in (12, 6)]
    f = B.window_features(work + then_quiet, NOW)
    assert f["keystrokes_per_min_60m"] > 0 and f["keystrokes_per_min_15m"] == 0
    assert f["active_share_15m"] < 0.1


def test_session_start_is_not_diluted():
    f = B.window_features([ev(0.5 - 0.1 * i, "CLICK") for i in range(5)], NOW)
    # 5 clicks in the first 30 seconds of a session: same rate in every window
    assert f["clicks_per_min_1m"] == f["clicks_per_min_60m"] == 10


def test_no_events():
    f = B.window_features([], NOW)
    assert f["events_per_min_60m"] == 0 and f["active_share_1m"] == 0


def test_build_includes_the_windows_as_numbers():
    ctx = B.build([ev(1, "CLICK"), ev(0.2, "TAB_SWITCHED", url="https://a.com")], task="essay")
    assert "active_share_15m" in ctx["features"]
    assert all(isinstance(v, (int, float)) for k, v in ctx["features"].items() if k.endswith(("_1m", "_5m", "_15m", "_60m", "_change")))
