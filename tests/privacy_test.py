"""Account safety and your data (Trackerr running: ./start.sh).

A made-up person signs up, records a session, downloads everything Trackerr keeps, then
deletes the account and checks that nothing is left and their personal model is gone."""
import json
import subprocess
import time
import uuid

from smoke_test import call

page = {"url": "https://example.com/notes", "title": "Speech recognition notes"}
WATCH = [("URL_CHANGED", page), ("MEDIA_PLAY", page)] + [("SCROLL_EVENT", {**page, "scrollPercent": 5})] * 4
DRIFT = [("URL_CHANGED", page), ("TAB_SWITCHED", page), ("SCROLL_EVENT", {**page, "scrollPercent": 70})] * 2


def session(token, steps):
    _, s = call("POST", "/api/sessions/start", token, {"task": "speech recognition essay"})
    sid, start = s["sessionId"], int(time.time() * 1000) - len(steps) * 2000
    call("POST", "/api/events/batch", token, {"events": [
        {"eventType": k, "sessionId": sid, "timestamp": start + i * 2000, "data": d} for i, (k, d) in enumerate(steps)]})
    for _ in range(20):
        time.sleep(1)
        _, f = call("GET", f"/api/sessions/{sid}/focus", token)
        if f and f["focusScore"] is not None:
            return sid, f
    raise AssertionError("no score")

ok = {}
name = "privacy-" + uuid.uuid4().hex[:8]
email = f"{name}@example.com"
good = "violet-kettle-" + uuid.uuid4().hex[:6]

st, _ = call("POST", "/api/users/register", None, {"email": email, "username": name, "password": "short"})
ok["a short password is refused"] = st == 400
st, r = call("POST", "/api/users/register", None, {"email": email, "username": name, "password": good})
token = r["token"]

for _ in range(5):
    call("POST", "/api/users/login", None, {"email": email, "password": "wrong-" + uuid.uuid4().hex})
st, _ = call("POST", "/api/users/login", None, {"email": email, "password": good})
ok["after 5 wrong passwords, even the right one waits"] = st == 429

# enough labels for a personal model file to exist
for i in range(30):
    sid, _ = session(token, DRIFT if i % 2 else WATCH)
    call("POST", "/api/training/feedback", token, {"sessionId": sid, "distracted": bool(i % 2)})
time.sleep(4)

st, data = call("GET", "/api/users/me/export", token)
ok["export has sessions, events, scores and labels"] = st == 200 and all(len(data[k]) > 0 for k in ("sessions", "events", "focusScores", "labels"))
ok["export never includes the password hash"] = "hashed_password" not in json.dumps(data) and good not in json.dumps(data)
user_id = data["account"]["id"]


def model_files():
    out = subprocess.run(["docker", "compose", "exec", "-T", "lgbm", "sh", "-c", f"ls models/users/ 2>/dev/null | grep -c {user_id} || true"],
                         capture_output=True, text=True).stdout.strip()
    return int(out or 0)


ok["a personal model file was saved"] = model_files() > 0
st, _ = call("POST", "/api/users/me/delete", token, {"password": "not-it"})
ok["delete needs the password"] = st == 403
st, _ = call("POST", "/api/users/me/delete", token, {"password": good})
ok["account deleted"] = st == 200
ok["the old sign-in stops working"] = call("GET", "/api/users/me", token)[0] == 401
ok["the personal model file is gone"] = model_files() == 0
leftover = subprocess.run(["docker", "compose", "exec", "-T", "db", "psql", "-U", "trackerr", "-tAc",
                           "select (select count(*) from sessions where user_id=$$%s$$)+(select count(*) from events where user_id=$$%s$$)"
                           "+(select count(*) from focus_states where user_id=$$%s$$)+(select count(*) from training_labels where user_id=$$%s$$)" % ((user_id,) * 4)],
                          capture_output=True, text=True).stdout.strip()
ok["no rows left in the database"] = leftover == "0"

for k, v in ok.items():
    print("PASS" if v else "FAIL", k)
raise SystemExit(0 if all(ok.values()) else 1)
