"""End-to-end check against a running Trackerr (./start.sh first).

Plays a focused session and a distracted one as a made-up user, then checks
the scores and that private data stays private. Standard library only.
"""
import atexit
import json
import os
import time
import urllib.error
import urllib.request
import uuid

API = "http://localhost:8000"


def call(method, path, token=None, body=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, None


def remove_user(token, password):
    """Test accounts are deleted when a test ends, so they do not pile up in your database."""
    status, _ = call("POST", "/api/users/me/delete", token, {"password": password})
    if status != 200:
        print(f"note: a test account was not removed ({status})")


def new_user():
    name, password = f"test-{uuid.uuid4().hex[:8]}", uuid.uuid4().hex
    status, user = call("POST", "/api/users/register", body={
        "email": f"{name}@example.com", "username": name, "password": password})
    assert status == 200, f"register failed: {status}"
    if not os.environ.get("KEEP_FOR_UI"):
        atexit.register(remove_user, user["token"], password)
    return user["token"]


def beats(from_min, to_min=0):
    """The extension checks in every 5 seconds while the computer is awake: (milliseconds from now, type, data)."""
    return [(-t * 1000, "HEARTBEAT", {"windowFocused": True}) for t in range(int(from_min * 60), int(to_min * 60) - 1, -5)]


def play(token, task, steps):
    """Send events ending now, two seconds apart, and return (session id, focus result)."""
    _, session = call("POST", "/api/sessions/start", token, {"task": task})
    sid = session["sessionId"]
    start = int(time.time() * 1000) - len(steps) * 2000
    events = [{"eventType": kind, "sessionId": sid, "timestamp": start + i * 2000, "data": data}
              for i, (kind, data) in enumerate(steps)]
    status, _ = call("POST", "/api/events/batch", token, {"events": events})
    assert status == 200, f"events failed: {status}"
    for _ in range(30):
        time.sleep(1)
        _, focus = call("GET", f"/api/sessions/{sid}/focus", token)
        if focus and focus["focusScore"] is not None:
            return sid, focus
    raise AssertionError("no focus score after 30 seconds")


paper = {"url": "https://docs.google.com/document/d/1", "title": "Speech recognition essay"}
video = {"url": "https://www.youtube.com/watch?v=1", "title": "Funny cat compilation"}
working = [("URL_CHANGED", paper)] + [
    ("TYPING_STOPPED", {**paper, "wpm": 55, "durationMs": 5000, "keystrokeCount": 40})] * 12
drifting = [("URL_CHANGED", video), ("TAB_SWITCHED", video), ("MEDIA_PLAY", video)] * 5
task = "speech recognition essay"

def main():
    def app(name, idle=2):
        return ("DESKTOP_ACTIVITY", {"app": name, "idleSeconds": idle, "away": idle >= 180})


    in_notes = [("URL_CHANGED", paper), ("WINDOW_BLURRED", {})] + [app("Notes")] * 6
    away = [app("Notes")] * 3 + [app("Notes", 240)] * 3
    texting = [app("Messages")] * 6


    def jana_session(token):
        """What Jana's real session looked like: Chrome left 6 minutes ago, then only pings."""
        _, session = call("POST", "/api/sessions/start", token, {"task": task})
        sid, now = session["sessionId"], int(time.time() * 1000)
        events = [{"eventType": "WINDOW_BLURRED", "sessionId": sid, "timestamp": now - 400_000, "data": {}}]
        events += [{"eventType": "HEARTBEAT", "sessionId": sid, "timestamp": now - ms,
                    "data": {"activeUrl": "http://localhost:3000/", "windowFocused": False}}
                   for ms in range(395_000, 0, -5_000)]
        call("POST", "/api/events/batch", token, {"events": events})
        time.sleep(4)
        return call("GET", f"/api/sessions/{sid}/focus", token)[1]


    def idle_session(token):
        _, session = call("POST", "/api/sessions/start", token, {"task": task})
        sid, now = session["sessionId"], int(time.time() * 1000)
        events = [{"eventType": "IDLE_STATE_CHANGED", "sessionId": sid, "timestamp": now - 300_000, "data": {"state": "idle"}}]
        events += [{"eventType": "HEARTBEAT", "sessionId": sid, "timestamp": now - ms,
                    "data": {"activeUrl": "https://docs.google.com/document/d/1", "windowFocused": True}}
                   for ms in range(295_000, 0, -5_000)]
        call("POST", "/api/events/batch", token, {"events": events})
        time.sleep(4)
        return call("GET", f"/api/sessions/{sid}/focus", token)[1]

    token, stranger = new_user(), new_user()
    call("PATCH", "/api/preferences", token, {"profileData": {"workApps": ["Notes"], "distractionApps": ["Messages"]}})
    focused_id, focused = play(token, task, working)
    _, distracted = play(token, task, drifting)
    _, drifted = play(token, task, working + drifting)
    _, returned = play(token, task, drifting + working)

    _, notes = play(token, task, in_notes)
    _, gone = play(token, task, away)
    _, phone_app = play(token, task, texting)
    outside = jana_session(token)
    idle = idle_session(token)

    # Each check judges one moment, so it reads the score before smoothing (the alarm, which
    # needs about a minute off task, is tested in context_builder/tests/test_steady.py).
    for r in (focused, distracted, notes, gone, phone_app, idle):
        r["focusScore"], r["isDistracted"] = r["rawFocusScore"], r["rawIsDistracted"]
    for label, r in [("focused", focused), ("distracted", distracted),
                     ("work, then drift", drifted), ("drift, then work", returned),
                     ("working in Notes", notes), ("away from the Mac", gone), ("in Messages", phone_app),
                     ("outside Chrome", outside), ("idle 6 min", idle)]:
        print(f"{label:17} focus {r['focusScore']:.2f}  model {(r['lightgbmScore'] or 0):.2f}  "
              f"distracted {r['isDistracted']}  {r['explanation']}")

    checks = {
        "focused session is not flagged": not focused["isDistracted"],
        "distracted session is flagged": distracted["isDistracted"],
        "clear gap between them": focused["focusScore"] - distracted["focusScore"] > 0.3,
        "model service is really used": abs(focused["lightgbmScore"] - distracted["lightgbmScore"]) > 0.05,
        "working in Notes is focused": not notes["isDistracted"] and notes["focusScore"] > 0.6,
        "away from the Mac is flagged": gone["isDistracted"],
        "Messages app is flagged": phone_app["isDistracted"],
        "outside Chrome is not called on-task": "align" not in outside["explanation"] and outside["intent"] == "elsewhere",
        "6 minutes idle is flagged": idle["isDistracted"],
        "apps seen are offered in Preferences": call("GET", "/api/events/apps", token)[1][:2] == ["Notes", "Messages"] or
            set(call("GET", "/api/events/apps", token)[1]) >= {"Notes", "Messages"},
        "old master token is rejected": call("GET", "/api/events", "INTERNAL")[0] == 401,
        "strangers cannot see a session": call("GET", f"/api/sessions/{focused_id}/focus", stranger)[0] == 404,
        "users cannot write scores": call("POST", f"/api/sessions/{focused_id}/focus-state", token, {})[0] == 403,
    }
    for name, ok in checks.items():
        print("PASS" if ok else "FAIL", name)
    raise SystemExit(0 if all(checks.values()) else 1)


if __name__ == "__main__":
    main()
