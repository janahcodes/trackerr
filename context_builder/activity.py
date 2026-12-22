"""
What part of your task you are on: Writing, Shopping, Coding...

A small text model (all-MiniLM-L6-v2, runs locally) reads the page title and site, or
the app name outside Chrome, and picks the closest activity. Your corrections are kept as
examples and win over the model when a new page looks like one you corrected.

The activity list is only a starting point; everyone edits their own in Preferences.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from urllib.parse import urlparse

import numpy as np

# Starting activities, each with a few words the model compares pages against.
DEFAULT_ACTIVITIES = [
    {"name": "Writing", "description": "writing an essay, report, document or notes in a word processor"},
    {"name": "Reading", "description": "reading an article, paper, book or documentation"},
    {"name": "Researching", "description": "searching the web and comparing sources"},
    {"name": "Coding", "description": "programming, code editor, notebook, repository, terminal"},
    {"name": "Studying", "description": "online course, lecture, slides, homework, flashcards"},
    {"name": "Email and messages", "description": "email inbox, chat, messaging app"},
    {"name": "Planning", "description": "calendar, to-do list, tasks, project board"},
    {"name": "Shopping", "description": "online store, product page, cart, checkout"},
    {"name": "Social media", "description": "social feed, posts, reels, timeline"},
    {"name": "Watching videos", "description": "watching videos, streaming shows or movies"},
]
OUTSIDE = "Outside Chrome"
CORRECTION_MATCH = 0.8   # how alike a page must be to one you corrected for your answer to win
BLIP_S = 20              # a detour shorter than this between two parts of the same activity is ignored
PAUSE_S = 120            # shown as "paused" after this long without typing, scrolling or clicking
INPUT_EVENTS = {"TYPING_STARTED", "TYPING_STOPPED", "KEYSTROKE", "INPUT_CHANGED", "SCROLL_EVENT",
                "CLICK", "SEARCH_PERFORMED", "TEXT_COPIED", "KEYBOARD_SHORTCUT"}
PAGE_EVENTS = {"URL_CHANGED", "TAB_SWITCHED", "PAGE_LOADED"}

_model = None
_cache: dict[str, np.ndarray] = {}


def _embed(texts: list[str]) -> list[np.ndarray]:
    global _model
    missing = [t for t in dict.fromkeys(texts) if t not in _cache]
    if missing:
        if _model is None:
            from fastembed import TextEmbedding
            _model = TextEmbedding("sentence-transformers/all-MiniLM-L6-v2",
                                   cache_dir=os.getenv("MODEL_CACHE", "/root/.cache/fastembed"))
        for t, v in zip(missing, _model.embed(missing)):
            _cache[t] = np.asarray(v, dtype=np.float32)
        if len(_cache) > 5000:
            _cache.clear()
    return [_cache[t] for t in texts]


def _ms(t) -> int:
    """Event time in milliseconds; the API sends ISO text, tests send numbers."""
    if isinstance(t, (int, float)):
        return int(t)
    try:
        d = datetime.fromisoformat(str(t).replace("Z", "+00:00"))
        return int((d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp() * 1000)
    except ValueError:
        return 0


def activities_for(prefs: dict) -> list[dict]:
    custom = ((prefs or {}).get("profileData") or {}).get("activities")
    return [a for a in custom if a.get("name")] if custom else DEFAULT_ACTIVITIES


def page_text(e: dict) -> str:
    d = e.get("data") or {}
    url = e.get("url") or d.get("url") or ""
    title = e.get("page_title") or d.get("title") or ""
    domain = e.get("domain") or urlparse(url).netloc.removeprefix("www.")
    return " · ".join(p for p in (title.strip(), domain) if p)


def classify(texts: list[str], prefs: dict) -> list[tuple[str, float]]:
    """For each text: (activity, how sure, 0-1)."""
    if not texts:
        return []
    acts = activities_for(prefs)
    examples = [x for x in ((prefs or {}).get("profileData") or {}).get("activityExamples", [])
                if x.get("text") and x.get("activity")]
    vecs = _embed(texts)
    act_vecs = np.stack(_embed([f"{a['name']}: {a.get('description', '')}" for a in acts]))
    ex_vecs = np.stack(_embed([x["text"] for x in examples])) if examples else None
    out = []
    for v in vecs:
        if ex_vecs is not None:
            sims = ex_vecs @ v
            best = int(np.argmax(sims))
            if sims[best] >= CORRECTION_MATCH:
                out.append((examples[best]["activity"], float(sims[best])))
                continue
        sims = act_vecs @ v
        best = int(np.argmax(sims))
        out.append((acts[best]["name"], float(sims[best])))
    return out


def timeline(events: list[dict], prefs: dict, now_ms: int) -> list[dict]:
    """One entry per change of activity, oldest first."""
    events = sorted(({**e, "timestamp": _ms(e.get("timestamp"))} for e in events), key=lambda e: e["timestamp"])
    steps = []          # (time, text) whenever what you look at changes
    inputs = []         # times you typed, scrolled or clicked
    away = []           # (time, away?) from the Mac helper
    last_page = ""
    for e in events:
        t, kind, d = e.get("timestamp") or 0, e.get("event_type"), e.get("data") or {}
        if kind in PAGE_EVENTS:
            text = page_text(e)
            if text:
                last_page = text
                steps.append((t, text))
        elif kind == "WINDOW_BLURRED":
            steps.append((t, OUTSIDE))
        elif kind == "WINDOW_FOCUSED" and last_page:
            steps.append((t, last_page))
        elif kind == "DESKTOP_ACTIVITY":
            away.append((t, bool(d.get("away"))))
            if d.get("app"):
                steps.append((t, f"{d['app']} (Mac app)"))
        if kind in INPUT_EVENTS:
            inputs.append(t)
    if not steps:
        return []

    unique = [s for s in dict.fromkeys(s for _, s in steps) if s != OUTSIDE]
    labels = dict(zip(unique, classify(unique, prefs)))
    segs: list[dict] = []
    for t, text in steps:
        act, sure = (OUTSIDE, 1.0) if text == OUTSIDE else labels[text]
        if segs and segs[-1]["activity"] == act:
            segs[-1]["texts"].append(text)
            continue
        segs.append({"activity": act, "start": t, "texts": [text], "sure": sure})
    for i, s in enumerate(segs):
        s["end"] = segs[i + 1]["start"] if i + 1 < len(segs) else now_ms

    # Back and forth for the same thing is one activity: drop short detours and join.
    merged: list[dict] = []
    for s in segs:
        short = s["end"] - s["start"] < BLIP_S * 1000
        if merged and short and s is not segs[-1]:
            merged[-1]["end"] = s["end"]
            continue
        if merged and merged[-1]["activity"] == s["activity"]:
            merged[-1]["end"] = s["end"]
            merged[-1]["texts"] += s["texts"]
            continue
        merged.append(dict(s))

    result = []
    for s in merged:
        last_input = max((t for t in inputs if s["start"] <= t <= s["end"]), default=s["start"])
        idle_s = (s["end"] - last_input) / 1000 if s["activity"] != OUTSIDE else 0
        texts = list(dict.fromkeys(s["texts"]))
        result.append({
            "activity": s["activity"],
            "start": s["start"], "end": s["end"],
            "minutes": round((s["end"] - s["start"]) / 60000, 1),
            "pausedMinutes": int(idle_s // 60) if idle_s >= PAUSE_S else 0,
            "away": bool(s is merged[-1] and away and away[-1][1]),
            "example": texts[-1],   # what a correction will teach
            "pages": len(texts),
            "sure": round(s["sure"], 2),
        })
    return result


def current_activity(events: list[dict], prefs: dict, now_ms: int) -> str:
    """The activity right now, for the focus model to learn from."""
    try:
        t = timeline(events[-200:], prefs, now_ms)
        return t[-1]["activity"] if t else ""
    except Exception:
        return ""
