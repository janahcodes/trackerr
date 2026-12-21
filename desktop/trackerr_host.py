#!/usr/bin/env python3
"""Trackerr Mac helper. Chrome starts it by itself (native messaging) the moment you
leave Chrome during a session, and stops it when you come back.

While it runs it tells the extension only:
  - the name of the app in front, when it changes
  - whether you have stopped using the keyboard, mouse or trackpad for 3 minutes
No window titles, screenshots or typing, and no special Mac permissions.
"""
import json
import re
import struct
import subprocess
import sys
import threading
import time

AWAY_AFTER = 180  # seconds with no input before you count as away
CHECK_EVERY = 1   # seconds; checks stay on this Mac, a message is sent only when something changes
ASK_CHOICES = ["On my phone", "Break", "Thinking or reading"]


def front_app() -> str:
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
    try:
        out = subprocess.run(["ioreg", "-c", "IOHIDSystem", "-d", "4"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return 0.0
    return parse_idle(out)


def parse_idle(ioreg_output: str) -> float:
    m = re.search(r'"HIDIdleTime" = (\d+)', ioreg_output)
    return int(m.group(1)) / 1e9 if m else 0.0


def ask_what_happened(minutes: int) -> str | None:
    """A small Mac dialog after time away. Closes by itself after 2 minutes."""
    buttons = ", ".join(f'"{c}"' for c in ASK_CHOICES)
    script = (f'display dialog "Trackerr: you were away for about {minutes} min. What were you doing?" '
              f'buttons {{{buttons}}} with title "Trackerr" giving up after 120')
    try:
        out = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=130).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"button returned:([^,]+)", out)
    return m.group(1).strip() if m and m.group(1).strip() else None


def send(message: dict):
    """Chrome's native messaging format: 4-byte length, then JSON."""
    data = json.dumps(message).encode()
    sys.stdout.buffer.write(struct.pack("<I", len(data)) + data)
    sys.stdout.buffer.flush()


class Watcher:
    """Decides when something worth sending has changed."""

    def __init__(self):
        self.app, self.away, self.away_since = None, False, None

    def update(self, app: str, idle: float, now: float) -> list[dict]:
        out = []
        away = idle >= AWAY_AFTER
        if app != self.app or away != self.away:
            out.append({"type": "app", "app": app, "idleSeconds": round(idle), "away": away})
        if away and not self.away:
            self.away_since = now - idle
        if not away and self.away and self.away_since is not None:
            out.append({"type": "back", "awayMinutes": max(1, round((now - self.away_since) / 60))})
            self.away_since = None
        self.app, self.away = app, away
        return out


def main():
    # Chrome closes stdin when the extension disconnects: then stop.
    stop = threading.Event()
    threading.Thread(target=lambda: (sys.stdin.buffer.read(), stop.set()), daemon=True).start()
    watcher = Watcher()
    while not stop.is_set():
        for message in watcher.update(front_app(), idle_seconds(), time.time()):
            if message["type"] == "back":
                label = ask_what_happened(message["awayMinutes"])
                if label:
                    send({"type": "label", "label": label, "awayMinutes": message["awayMinutes"]})
            else:
                send(message)
        stop.wait(CHECK_EVERY)


if __name__ == "__main__":
    main()
