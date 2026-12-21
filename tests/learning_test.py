"""Checks that Trackerr learns a person's own habits (Trackerr running: ./start.sh).

A made-up person studies from YouTube lectures (the starter rules call that distracted) and
drifts on GitHub trending pages (the starter rules call that productive). After 40 labels,
their own model should take over, beat the starter rules, and get both cases right.
"""
import time

from smoke_test import call, new_user

lecture = {"url": "https://www.youtube.com/watch?v=lecture", "title": "Speech recognition lecture 4"}
trending = {"url": "https://github.com/trending", "title": "Trending repositories"}
WATCH = [("URL_CHANGED", lecture), ("MEDIA_PLAY", lecture)] + [("SCROLL_EVENT", {**lecture, "scrollPercent": 40})] * 4
DRIFT = [("URL_CHANGED", trending), ("TAB_SWITCHED", trending), ("SCROLL_EVENT", {**trending, "scrollPercent": 70})] * 2


def session(token, steps):
    _, s = call("POST", "/api/sessions/start", token, {"task": "speech recognition essay"})
    sid, start = s["sessionId"], int(time.time() * 1000) - len(steps) * 2000
    events = [{"eventType": k, "sessionId": sid, "timestamp": start + i * 2000, "data": d} for i, (k, d) in enumerate(steps)]
    call("POST", "/api/events/batch", token, {"events": events})
    for _ in range(20):
        time.sleep(1)
        _, f = call("GET", f"/api/sessions/{sid}/focus", token)
        if f and f["focusScore"] is not None:
            return sid, f
    raise AssertionError("no score")


token = new_user()
before_watch = session(token, WATCH)[1]
before_drift = session(token, DRIFT)[1]
print(f"starter: lecture distracted={before_watch['isDistracted']}, trending distracted={before_drift['isDistracted']}")

for i in range(40):
    drifting = i % 2 == 1
    sid, _ = session(token, DRIFT if drifting else WATCH)
    status, _ = call("POST", "/api/training/feedback", token, {"sessionId": sid, "distracted": drifting})
    assert status == 200, f"feedback failed: {status}"

time.sleep(5)  # last retraining runs in the background
_, st = call("GET", "/api/training/status", token)
print("status:", {k: st.get(k) for k in ("labels", "active", "modelAccuracy", "starterAccuracy", "reason", "topFeatures")})
after_watch = session(token, WATCH)[1]
after_drift = session(token, DRIFT)[1]
print(f"after: lecture {after_watch['focusScore']:.2f} ({after_watch['explanation']}), "
      f"trending {after_drift['focusScore']:.2f} ({after_drift['explanation']})")

checks = {
    "starter rules get this person wrong": before_watch["isDistracted"] or not before_drift["isDistracted"],
    "40 labels saved": st.get("labels") == 40,
    "own model beats the starter rules": st.get("active") and st["modelAccuracy"] > st["starterAccuracy"],
    "lecture now counts as focus": not after_watch["isDistracted"] and after_watch["model"] == "personal",
    "trending now counts as distraction": after_drift["isDistracted"] and after_drift["model"] == "personal",
}
for name, ok in checks.items():
    print("PASS" if ok else "FAIL", name)
raise SystemExit(0 if all(checks.values()) else 1)
