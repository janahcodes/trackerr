"""Checks the dashboard's day by activity end to end (Trackerr running: ./start.sh).

Two made-up sessions today: writing then shopping, stopped; then reading, still going.
The stopped session must not keep counting after it stopped."""
import os
import time
from datetime import datetime, timedelta, timezone

from smoke_test import call, new_user

M = 60_000
token = new_user()
now = int(time.time() * 1000)


def session(task, steps):
    _, s = call("POST", "/api/sessions/start", token, {"task": task})
    sid = s["sessionId"]
    call("POST", "/api/events/batch", token, {"events": [{"eventType": k, "sessionId": sid, "timestamp": now + t, "data": d} for t, k, d in steps]})
    return sid


docs = {"url": "https://docs.google.com/document/d/1", "title": "Speech recognition essay - Google Docs"}
typing = [(-m * M, "TYPING_STOPPED", {"keystrokeCount": 120}) for m in range(49, 35, -1)]   # typing every minute
first = session("essay", [(-50 * M, "URL_CHANGED", docs), *typing,
                          (-35 * M, "URL_CHANGED", {"url": "https://www.amazon.com/dp/B0", "title": "Wireless headphones: Amazon.com: Electronics"}),
                          (-34 * M, "SCROLL_EVENT", {"scrollPercent": 40})])
call("POST", f"/api/sessions/{first}/stop", token)   # stopped now; its events end 34 minutes ago
second = session("reading", [(-2 * M, "URL_CHANGED", {"url": "https://arxiv.org/abs/1", "title": "Attention is all you need - arXiv"}),
                             (-1 * M, "SCROLL_EVENT", {"scrollPercent": 30})])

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
    "nobody else sees this day": other and other["activities"] == [],
}
for name, ok in checks.items():
    print("PASS" if ok else "FAIL", name)
if os.environ.get("KEEP_FOR_UI"):
    open(os.environ["KEEP_FOR_UI"], "w").write(token)
else:
    call("POST", f"/api/sessions/{second}/stop", token)
raise SystemExit(0 if all(checks.values()) else 1)
