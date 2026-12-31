"""Checks that Trackerr learns a person's own habits (Trackerr running: ./start.sh).

A made-up person thinks best with a lo-fi music stream open (the starter rules see a page
unrelated to the task and call that distracted), and procrastinates in a Reddit thread about
their very topic (the page matches the task, so the starter rules call that focused). Only the
person's own labels can teach this. After 40 labels, their own model should take over, beat
the starter rules, and get both cases right.
"""
import time

from smoke_test import call, new_user

music = {"url": "https://www.youtube.com/watch?v=lofi", "title": "lofi hip hop radio - beats to relax/study to - YouTube"}
thread = {"url": "https://www.reddit.com/r/speechrecognition/comments/1", "title": "Speech recognition essay ideas? : r/speechrecognition"}
WATCH = [("URL_CHANGED", music), ("MEDIA_PLAY", music)] + [("SCROLL_EVENT", {**music, "scrollPercent": 5})] * 4
DRIFT = [("URL_CHANGED", thread), ("TAB_SWITCHED", thread), ("SCROLL_EVENT", {**thread, "scrollPercent": 70})] * 2


def session(token, steps):
    _, s = call("POST", "/api/sessions/start", token, {"task": "speech recognition essay"})
    sid, start = s["sessionId"], int(time.time() * 1000) - len(steps) * 2000
    events = [{"eventType": k, "sessionId": sid, "timestamp": start + i * 2000, "data": d} for i, (k, d) in enumerate(steps)]
    call("POST", "/api/events/batch", token, {"events": events})
    for _ in range(20):
        time.sleep(1)
        _, f = call("GET", f"/api/sessions/{sid}/focus", token)
        if f and f["focusScore"] is not None:
            # One moment on its own: the score before smoothing over the last minute.
            f["focusScore"], f["isDistracted"] = f["rawFocusScore"], f["rawIsDistracted"]
            return sid, f
    raise AssertionError("no score")


token = new_user()
before_watch = session(token, WATCH)[1]
before_drift = session(token, DRIFT)[1]
print(f"starter: music distracted={before_watch['isDistracted']}, thread distracted={before_drift['isDistracted']}")

for i in range(40):
    drifting = i % 2 == 1
    sid, _ = session(token, DRIFT if drifting else WATCH)
    status, _ = call("POST", "/api/training/feedback", token, {"sessionId": sid, "distracted": drifting})
    assert status == 200, f"feedback failed: {status}"

for _ in range(30):   # the last retraining runs in the background, slower on a busy computer
    time.sleep(1)
    _, st = call("GET", "/api/training/status", token)
    if st.get("labels") == 40:
        break
print("status:", {k: st.get(k) for k in ("labels", "active", "modelAccuracy", "starterAccuracy", "reason", "topFeatures")})
after_watch = session(token, WATCH)[1]
after_drift = session(token, DRIFT)[1]
print(f"after: music {after_watch['focusScore']:.2f} ({after_watch['explanation']}), "
      f"thread {after_drift['focusScore']:.2f} ({after_drift['explanation']})")

checks = {
    "starter rules get this person wrong": before_watch["isDistracted"] or not before_drift["isDistracted"],
    "40 labels saved": st.get("labels") == 40,
    "own model beats the starter rules": st.get("active") and st["modelAccuracy"] > st["starterAccuracy"],
    "music stream now counts as focus": not after_watch["isDistracted"] and after_watch["model"] == "personal",
    "topic thread now counts as distraction": after_drift["isDistracted"] and after_drift["model"] == "personal",
}
for name, ok in checks.items():
    print("PASS" if ok else "FAIL", name)
raise SystemExit(0 if all(checks.values()) else 1)
