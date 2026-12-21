"""Trackerr Mac helper: lets Trackerr see work you do outside Chrome.

While a Trackerr session is running it sends, every 15 seconds:
  - the name of the app in front (for example "Notes")
  - whether that app is work or a distraction, from your list in desktop/my_apps.txt
  - how many seconds since you last used the keyboard, mouse or trackpad
Nothing else: no window titles, no screenshots, no typing. It needs no
special Mac permissions. When you come back after 3 minutes away, it asks
what you were doing, and your answer helps train your focus model.

Run:  double-click "Start Mac helper.command", or python3 desktop/trackerr_helper.py
      (stop with Ctrl+C or by closing the window)
"""
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API = os.getenv("TRACKERR_API", "http://localhost:8000")
EVERY = 15        # seconds between reports
AWAY_AFTER = 180  # seconds with no input before you count as away
ASK_CHOICES = ["On my phone", "Break", "Thinking or reading"]
HERE = Path(__file__).parent
MY_APPS = HERE / "my_apps.txt"


def load_my_apps() -> dict[str, str]:
    """Your own app list. Created from my_apps.example.txt on the first run; it stays on your computer."""
    if not MY_APPS.exists():
        shutil.copy(HERE / "my_apps.example.txt", MY_APPS)
        print(f"Made your app list: {MY_APPS}  (edit it any time)")
    return parse_my_apps(MY_APPS.read_text())


def parse_my_apps(text: str) -> dict[str, str]:
    apps = {}
    for line in text.splitlines():
        kind, _, names = line.partition(":")
        kind = kind.strip().lower()
        if kind in ("work", "distraction") and not line.lstrip().startswith("#"):
            for name in names.split(","):
                if name.strip():
                    apps[name.strip().lower()] = kind
    return apps


def front_app() -> str:
    """Name of the app in front, read with macOS's lsappinfo (no permission needed)."""
    try:
        asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True, timeout=5).stdout.strip()
        out = subprocess.run(["lsappinfo", "info", "-only", "name", asn], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    return parse_app_name(out)


def parse_app_name(lsappinfo_output: str) -> str:
    m = re.search(r'"(?:LSDisplayName|CFBundleName)"="([^"]*)"', lsappinfo_output)
    return m.group(1) if m else ""


def idle_seconds() -> float:
    """Seconds since the last keyboard, mouse or trackpad input."""
    try:
        out = subprocess.run(["ioreg", "-c", "IOHIDSystem", "-d", "4"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return 0.0
    return parse_idle(out)


def parse_idle(ioreg_output: str) -> float:
    m = re.search(r'"HIDIdleTime" = (\d+)', ioreg_output)
    return int(m.group(1)) / 1e9 if m else 0.0


def ask_what_happened(minutes: int) -> str | None:
    """A small Mac dialog. Closes by itself after 2 minutes if you ignore it."""
    buttons = ", ".join(f'"{c}"' for c in ASK_CHOICES)
    script = (f'display dialog "Trackerr: you were away for about {minutes} min. What were you doing?" '
              f'buttons {{{buttons}}} with title "Trackerr" giving up after 120')
    try:
        out = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=130).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"button returned:([^,]+)", out)
    return m.group(1).strip() if m and m.group(1).strip() else None


def call(method, path, token=None, body=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


KEYCHAIN = ["-s", "trackerr-helper", "-a", "login"]


def saved_token() -> str | None:
    """The sign-in from last time, kept in your Mac's Keychain (your password is never saved)."""
    r = subprocess.run(["security", "find-generic-password", *KEYCHAIN, "-w"], capture_output=True, text=True)
    return r.stdout.strip() or None


def sign_in(force: bool = False) -> str:
    if os.getenv("TRACKERR_TOKEN"):
        return os.environ["TRACKERR_TOKEN"]
    if not force and (token := saved_token()):
        try:
            call("GET", "/api/users/me", token)
            return token
        except urllib.error.HTTPError:
            pass  # expired: sign in again
    print("Sign in with your Trackerr account (it stays on this computer).")
    email = input("Email: ").strip()
    password = getpass.getpass("Password: ")
    token = call("POST", "/api/users/login", body={"email": email, "password": password})["token"]
    subprocess.run(["security", "add-generic-password", *KEYCHAIN, "-w", token, "-U"], capture_output=True)
    return token


def active_session(token) -> str | None:
    try:
        s = call("GET", "/api/sessions/active", token)
    except urllib.error.HTTPError:
        return None
    return (s or {}).get("sessionId") or (s or {}).get("id")


def send(token, session_id, kind, data):
    event = {"eventType": kind, "sessionId": session_id, "timestamp": int(time.time() * 1000), "data": data}
    call("POST", "/api/events/batch", token, {"events": [event]})


def main(rounds: int | None = None):
    my_apps = load_my_apps()
    token = sign_in()
    print("Running. It only reports while a Trackerr session is on. Ctrl+C to stop.")
    away_since = None
    done = 0
    while rounds is None or done < rounds:
        done += 1
        session_id = active_session(token)
        if session_id:
            app, idle = front_app(), idle_seconds()
            category = my_apps.get(app.lower(), "other")
            send(token, session_id, "DESKTOP_ACTIVITY", {"app": app, "idleSeconds": round(idle), "category": category})
            if idle >= AWAY_AFTER and away_since is None:
                away_since = time.time() - idle
            elif idle < EVERY and away_since is not None:
                minutes = max(1, round((time.time() - away_since) / 60))
                away_since = None
                label = ask_what_happened(minutes)
                if label:
                    send(token, session_id, "AWAY_LABELED", {"label": label, "awayMinutes": minutes})
        if rounds is None or done < rounds:
            time.sleep(EVERY)


if __name__ == "__main__":
    try:
        main(int(sys.argv[1]) if len(sys.argv) > 1 else None)
    except KeyboardInterrupt:
        print("\nStopped.")
    except urllib.error.URLError:
        raise SystemExit("Cannot reach Trackerr. Start it with ./start.sh first.")
