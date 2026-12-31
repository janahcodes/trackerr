"""Checks the side panel activity list end to end (Trackerr running: ./start.sh).

A made-up session: an essay in Google Docs, a quick look at a source, the same essay in
Word outside Chrome, then a shopping detour. Expect three lines (Writing, Shopping are
named by activity, not by site), and that a correction is remembered.
"""
import time

from smoke_test import beats, call, new_user

token = new_user()
_, s = call("POST", "/api/sessions/start", token, {"task": "speech recognition essay"})
sid = s["sessionId"]
now = int(time.time() * 1000)
M = 60_000
docs = {"url": "https://docs.google.com/document/d/1", "title": "Speech recognition essay - Google Docs"}
steps = [
    (-30 * M, "URL_CHANGED", docs), (-29 * M, "TYPING_STOPPED", {"keystrokeCount": 300}),
    (-20 * M, "URL_CHANGED", {"url": "https://scholar.google.com/q", "title": "Deep speech recognition - Google Scholar"}),
    (-20 * M + 10_000, "URL_CHANGED", docs), (-19 * M, "TYPING_STOPPED", {"keystrokeCount": 120}),
    (-15 * M, "WINDOW_BLURRED", {}), (-15 * M + 500, "DESKTOP_ACTIVITY", {"app": "Microsoft Word", "idleSeconds": 0, "away": False}),
    (-8 * M, "WINDOW_FOCUSED", {}),
    (-7 * M, "URL_CHANGED", {"url": "https://www.amazon.com/dp/B0", "title": "Wireless headphones: Amazon.com: Electronics"}),
    (-6 * M, "SCROLL_EVENT", {"scrollPercent": 50}),
]
call("POST", "/api/events/batch", token, {"events": [{"eventType": k, "sessionId": sid, "timestamp": now + t, "data": d} for t, k, d in steps + beats(30)]})

status, r = call("GET", f"/api/activity/session/{sid}", token)
lines = [x["activity"] for x in r["timeline"]]
print("lines:", [(x["activity"], x["minutes"], x["pausedMinutes"]) for x in r["timeline"]])

call("POST", "/api/activity/correct", token, {"example": r["timeline"][-1]["example"], "activity": "Break"})
_, after = call("GET", f"/api/activity/session/{sid}", token)
_, other = call("GET", f"/api/activity/session/{sid}", new_user())

checks = {
    "Docs and Word are one Writing line, the quick source look is not a line": lines[:1] == ["Writing"] and "Outside Chrome" not in lines,
    "shopping is named Shopping, not amazon.com": lines[-1] == "Shopping" and len(lines) == 2,
    "no typing for 6 min shows as paused": r["timeline"][-1]["pausedMinutes"] == 6,
    "correction is remembered": after["timeline"][-1]["activity"] == "Break" and "Break" in after["activities"],
    "nobody else can see this session": other is None or "timeline" not in (other or {}),
}
for name, ok in checks.items():
    print("PASS" if ok else "FAIL", name)
call("POST", f"/api/sessions/{sid}/stop", token)
raise SystemExit(0 if all(checks.values()) else 1)
