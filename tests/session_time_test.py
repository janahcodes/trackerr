"""Checks how long sessions say they were (Trackerr running: ./start.sh).

A closed lid must not count as focus time anywhere, and a forgotten session ends when it went quiet."""
import time

from smoke_test import beats, call, new_user

M = 60_000
now = int(time.time() * 1000)


def play(token, minutes_ago, events):
    _, s = call("POST", "/api/sessions/start", token, {"task": "essay", "at": now - minutes_ago * M})
    status, _ = call("POST", "/api/events/batch", token, {"events": [
        {"eventType": k, "sessionId": s["sessionId"], "timestamp": now + t, "data": d} for t, k, d in events]})
    assert status == 200, f"events failed: {status}"
    return s["sessionId"]


def minutes(token, sid):
    return call("GET", f"/api/sessions/{sid}", token)[1]["durationSeconds"] / 60


# 20 minutes of work, the lid closed for 2 hours, 10 more minutes of work.
sleeper = new_user()
sid = play(sleeper, 150, beats(150, 130) + beats(10))
running = minutes(sleeper, sid)
call("POST", f"/api/sessions/{sid}/stop", sleeper)
one = minutes(sleeper, sid)
end = call("GET", f"/api/sessions/{sid}", sleeper)[1]["endedAt"]
time.sleep(1.1)
call("POST", f"/api/sessions/{sid}/stop", sleeper)
same_end = call("GET", f"/api/sessions/{sid}", sleeper)[1]["endedAt"] == end
listed = call("GET", "/api/sessions", sleeper)[1][0]["durationSeconds"] / 60
overview = call("GET", "/api/analytics/overview", sleeper)[1]["totalFocusSeconds"] / 60
trend = sum(d["totalFocusSeconds"] for d in call("GET", "/api/analytics/daily-trend", sleeper)[1]) / 60
week = call("GET", "/api/analytics/weekly", sleeper)[1]["thisWeek"]["minutes"]
print("lid closed:", [round(x, 1) for x in (running, one, listed, overview, trend, week)])

# Started 10 hours ago, worked for an hour, never stopped. The next session closes it.
forgetful = new_user()
old = play(forgetful, 600, beats(600, 540))
new = play(forgetful, 0, [])
_, closed = call("GET", f"/api/sessions/{old}", forgetful)
wall = (time.mktime(time.strptime(closed["endedAt"][:19], "%Y-%m-%dT%H:%M:%S")) - time.mktime(time.strptime(closed["startedAt"][:19], "%Y-%m-%dT%H:%M:%S"))) / 60
print("forgotten:", round(wall, 1), "minutes from start to end")

# Docker's clock is 3 minutes behind: the browser's times are 3 minutes ahead of it.
late = new_user()
ahead = play(late, -3, [((3 * 60 + s) * 1000, "HEARTBEAT", {}) for s in range(0, 60, 5)])
call("POST", f"/api/sessions/{ahead}/stop", late)
behind = call("GET", f"/api/sessions/{ahead}", late)[1]["durationSeconds"]
print("server clock behind:", behind, "seconds")

# No events at all (the extension is off): the time from start to stop is all there is to go by.
silent = play(late, 30, [])
call("POST", f"/api/sessions/{silent}/stop", late)

checks = {
    "two hours asleep are not session time, running or stopped": 29 <= running <= 31 and 29 <= one <= 31,
    "list, overview, daily chart and week all agree": all(abs(x - one) < 0.2 for x in (listed, overview, trend, week)),
    "stopping twice does not move the end": same_end,
    "a forgotten session ends at its last event": 59 <= wall <= 61,
    "a server clock behind the browser gives no negative or missing time": 54 <= behind <= 56,
    "a session without events keeps its length": 29 <= minutes(late, silent) <= 31,
}
for name, ok in checks.items():
    print("PASS" if ok else "FAIL", name)
raise SystemExit(0 if all(checks.values()) else 1)
