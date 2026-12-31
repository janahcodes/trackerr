"""Checks the dashboard's day by activity end to end (Trackerr running: ./start.sh).

Two made-up sessions today: writing then shopping, stopped; then reading, still going.
The stopped session must not keep counting after it stopped."""
import os
import time
from datetime import datetime, timedelta, timezone

from smoke_test import beats, call, new_user

M = 60_000
token = new_user()
now = int(time.time() * 1000)


def session(task, steps):
    _, s = call("POST", "/api/sessions/start", token, {"task": task})
    sid = s["sessionId"]
    call("POST", "/api/events/batch", token, {"events": [{"eventType": k, "sessionId": sid, "timestamp": now + t, "data": d} for t, k, d in steps + beats(-steps[0][0] / M)]})
    return sid


docs = {"url": "https://docs.google.com/document/d/1", "title": "Speech recognition essay - Google Docs"}
typing = [(-m * M, "TYPING_STOPPED", {"keystrokeCount": 120}) for m in range(49, 35, -1)]   # typing every minute
first = session("essay", [(-50 * M, "URL_CHANGED", docs), *typing,
                          (-35 * M, "URL_CHANGED", {"url": "https://www.amazon.com/dp/B0", "title": "Wireless headphones: Amazon.com: Electronics"}),
                          (-34 * M, "SCROLL_EVENT", {"scrollPercent": 40})])
call("POST", f"/api/sessions/{first}/stop", token)   # stopped now; its events end 34 minutes ago
second = session("reading", [(-2 * M, "URL_CHANGED", {"url": "https://arxiv.org/abs/1", "title": "Attention is all you need - arXiv"}),
                             (-1 * M, "SCROLL_EVENT", {"scrollPercent": 30})])

# Three hours in one session: heartbeats alone (one every 5 seconds) are over 2,000 events. The
# writing at the start must still be in the side panel and in the day.
long_user = new_user()
_, s3 = call("POST", "/api/sessions/start", long_user, {"task": "essay"})
long_id = s3["sessionId"]
steps = [(-180 * M, "URL_CHANGED", docs), *[(-m * M, "TYPING_STOPPED", {"keystrokeCount": 120}) for m in range(179, 120, -1)],
         (-120 * M, "URL_CHANGED", {"url": "https://www.amazon.com/dp/B0", "title": "Wireless headphones: Amazon.com: Electronics"}),
         *[(-m * M, "SCROLL_EVENT", {"scrollPercent": 40}) for m in range(119, 0, -1)]]
call("POST", "/api/events/batch", long_user, {"events": [
    {"eventType": k, "sessionId": long_id, "timestamp": now + t, "data": d} for t, k, d in sorted(beats(180) + steps, key=lambda x: x[0])]})
call("POST", f"/api/sessions/{long_id}/stop", long_user)
_, panel = call("GET", f"/api/activity/session/{long_id}", long_user)
long_got = {x["activity"]: x["minutes"] for x in panel["timeline"]}
print("3-hour session:", long_got)

# The lid is closed for two hours with the essay open: no events at all, not even heartbeats.
_, s4 = call("POST", "/api/sessions/start", long_user, {"task": "essay"})
steps = [(-150 * M, "URL_CHANGED", docs), *[(-m * M, "TYPING_STOPPED", {"keystrokeCount": 120}) for m in [*range(149, 130, -1), *range(9, 0, -1)]]]
call("POST", "/api/events/batch", long_user, {"events": [
    {"eventType": k, "sessionId": s4["sessionId"], "timestamp": now + t, "data": d} for t, k, d in steps + beats(150, 130) + beats(10)]})
call("POST", f"/api/sessions/{s4['sessionId']}/stop", long_user)
_, panel = call("GET", f"/api/activity/session/{s4['sessionId']}", long_user)
slept = [(x["activity"], x["minutes"]) for x in panel["timeline"]]
print("lid closed for 2 hours:", slept)
hidden = call("GET", f"/api/events/silences?session_id={s4['sessionId']}", token)[1]

# Ask as someone for whom it is midday now, so the 50 minutes just played never cross midnight
# (run just after midnight, most of them would rightly belong to yesterday).
utc = datetime.now(timezone.utc)
offset = utc.hour * 60 + utc.minute - 12 * 60           # JavaScript's getTimezoneOffset(): UTC minus local
today = (utc - timedelta(minutes=offset)).strftime("%Y-%m-%d")
_, day = call("GET", f"/api/activity/day?date={today}&offset_min={offset}", token)
got = {a["activity"]: a["minutes"] for a in day["activities"]}
print("day:", got, "| sessions:", [(s["task"], s["total"]) for s in day["sessions"]])
_, other = call("GET", f"/api/activity/day?date={today}&offset_min={offset}", new_user())

checks = {
    "writing is about 15 minutes": 13 <= got.get("Writing", 0) <= 17,
    "both sessions are in the day": len(day["sessions"]) == 2,
    "a stopped session stops counting when it was stopped": day["sessions"][0]["total"] <= 52,
    "the page left open after shopping counts as paused, not shopping": got.get("Shopping", 99) <= 3 and got.get("Paused", 0) >= 30,
    "a 3-hour session keeps its first hour": 58 <= long_got.get("Writing", 0) <= 62 and 118 <= long_got.get("Shopping", 0) <= 122,
    "two hours asleep are Away, not Writing": [a for a, _ in slept] == ["Writing", "Away", "Writing"] and 118 <= slept[1][1] <= 122,
    "nobody else sees when the computer slept": hidden == {"silences": [], "last": None},
    "nobody else sees this day": other and other["activities"] == [],
}
for name, ok in checks.items():
    print("PASS" if ok else "FAIL", name)
if os.environ.get("KEEP_FOR_UI"):
    open(os.environ["KEEP_FOR_UI"], "w").write(token)
else:
    call("POST", f"/api/sessions/{second}/stop", token)
raise SystemExit(0 if all(checks.values()) else 1)
