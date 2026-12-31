"""
What part of your task you are on: Writing, Shopping, Coding...

A small text model (bge-small-en-v1.5, about 67 MB, runs locally) turns the page title
and site, or the app name outside Chrome, into numbers. A classifier trained on made-up
examples (activity_data.py) plus your own corrections picks the activity. When it is not
sure, the side panel shows the site or app name instead of guessing; tap it to teach it.

The activity list is only a starting point; everyone edits their own in Preferences.
Measured on a separate made-up test set: tests/eval_activity.py.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from urllib.parse import urlparse

import numpy as np

from activity_data import TRAIN

MODEL = "BAAI/bge-small-en-v1.5"

# Starting activities. The description and examples are training examples too, so an
# activity you add yourself is learned from the words you give it.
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
    {"name": "Listening to music", "description": "music or podcast player"},
]
OUTSIDE = "Outside Chrome"
AWAY = "Away"
CORRECTION_MATCH = 0.9    # a page this alike to one you corrected takes your answer directly
CORRECTION_WEIGHT = 5.0   # one correction counts as much as five starting examples
SURE_PRECISION = 0.9      # name an activity only where cross-validated guesses are right 9 times in 10
BLIP_S = 20               # a detour shorter than this between two parts of the same activity is ignored
PAUSE_S = 120             # shown as "paused" after this long without typing, scrolling or clicking
SILENCE_S = 300           # Chrome checks in every few seconds; this long without any event means the
                          # computer slept or Chrome was closed (longest seen while awake: 206 s in two real sessions)
INPUT_EVENTS = {"TYPING_STARTED", "TYPING_STOPPED", "KEYSTROKE", "INPUT_CHANGED", "SCROLL_EVENT",
                "CLICK", "SEARCH_PERFORMED", "TEXT_COPIED", "KEYBOARD_SHORTCUT"}
PAGE_EVENTS = {"URL_CHANGED", "TAB_SWITCHED", "PAGE_LOADED"}
# Everything timeline() reads. Asking for only these leaves out heartbeats (most of a session's
# events), so a long session keeps its beginning.
TIMELINE_EVENTS = PAGE_EVENTS | INPUT_EVENTS | {"WINDOW_BLURRED", "WINDOW_FOCUSED", "DESKTOP_ACTIVITY"}
# Pages and apps that are not part of any task: Trackerr itself, Chrome's own pages, the
# away question. They never start a line; time on them goes to the activity around them.
DASHBOARD_HOST = os.getenv("DASHBOARD_HOST", "localhost:3000")
SKIP_SITES = {"", "newtab", "extensions", "settings", "history", "downloads", DASHBOARD_HOST}
SKIP_APPS = {"osascript", "Trackerr"}
LOCKED_APPS = {"loginwindow", "ScreenSaverEngine"}

_model = None
_vectors: dict[str, np.ndarray] = {}
_classifiers: dict[str, dict] = {}


def _embed(texts: list[str]) -> np.ndarray:
    global _model
    missing = [t for t in dict.fromkeys(texts) if t not in _vectors]
    if missing:
        if _model is None:
            from fastembed import TextEmbedding
            _model = TextEmbedding(MODEL, cache_dir=os.getenv("MODEL_CACHE", "/root/.cache/fastembed"))
        for t, v in zip(missing, _model.embed(missing)):
            v = np.asarray(v, dtype=np.float32)
            _vectors[t] = v / np.linalg.norm(v)
        if len(_vectors) > 20000:
            _vectors.clear()
            return _embed(texts)
    return np.stack([_vectors[t] for t in texts])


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


def _corrections(prefs: dict) -> list[dict]:
    return [x for x in ((prefs or {}).get("profileData") or {}).get("activityExamples", [])
            if x.get("text") and x.get("activity")]


def page_text(e: dict) -> tuple[str, str]:
    """(text for the model, short name to show when unsure)."""
    d = e.get("data") or {}
    url = e.get("url") or d.get("url") or ""
    title = (e.get("page_title") or d.get("title") or "").strip()
    domain = e.get("domain") or urlparse(url).netloc.removeprefix("www.")
    if url.startswith("chrome://") or url.startswith("chrome-extension://"):
        domain = domain or "extensions"
    return " · ".join(p for p in (title, domain) if p), domain or title


# ── The classifier ───────────────────────────────────────────────────────────

def _train(X: np.ndarray, y: np.ndarray, w: np.ndarray, n: int, steps: int = 400) -> tuple:
    """Softmax (multinomial logistic) regression with weights, by gradient descent."""
    W, b, Y = np.zeros((X.shape[1], n)), np.zeros(n), np.eye(n)[y]
    w = w / w.mean()
    for _ in range(steps):
        Z = X @ W + b
        P = np.exp(Z - Z.max(1, keepdims=True))
        P /= P.sum(1, keepdims=True)
        G = (P - Y) * w[:, None] / len(X)
        W -= 2.0 * (X.T @ G + 1e-3 * W)
        b -= 2.0 * G.sum(0)
    return W, b


def _predict(model: tuple, X: np.ndarray) -> np.ndarray:
    W, b = model
    Z = X @ W + b
    P = np.exp(Z - Z.max(1, keepdims=True))
    return P / P.sum(1, keepdims=True)


def _classifier(prefs: dict) -> dict:
    acts = activities_for(prefs)
    fixes = _corrections(prefs)
    key = hashlib.sha1(json.dumps([acts, fixes], sort_keys=True).encode()).hexdigest()
    if key in _classifiers:
        return _classifiers[key]
    names = list(dict.fromkeys([a["name"] for a in acts] + [x["activity"] for x in fixes]))
    texts, ys, ws = [], [], []
    for a in acts:
        for t in TRAIN.get(a["name"], []) + [f"{a['name']}: {a.get('description', '')}"] + a.get("examples", []):
            texts.append(t); ys.append(names.index(a["name"])); ws.append(1.0)
    for x in fixes:
        texts.append(x["text"]); ys.append(names.index(x["activity"])); ws.append(CORRECTION_WEIGHT)
    X, y, w = _embed(texts), np.array(ys), np.array(ws)

    # Pick the "sure enough" cut-off by 5-fold cross-validation on the training data.
    # With only a handful of examples there is nothing to test on: name the closest one.
    if len(X) < 20:
        clf = {"names": names, "model": _train(X, y, w, len(names)), "cutoff": 0.0,
               "fix_vecs": _embed([x["text"] for x in fixes]) if fixes else None, "fixes": fixes}
        _classifiers[key] = clf
        return clf
    folds = np.random.default_rng(0).permutation(len(X)) % 5
    conf, ok = [], []
    for f in range(5):
        tr, te = folds != f, folds == f
        P = _predict(_train(X[tr], y[tr], w[tr], len(names)), X[te])
        conf += list(P.max(1)); ok += list(P.argmax(1) == y[te])
    conf, ok = np.array(conf), np.array(ok)
    cutoff = next((c for c in np.arange(0, 1, 0.01) if (conf >= c).any() and ok[conf >= c].mean() >= SURE_PRECISION), 1.0)

    clf = {"names": names, "model": _train(X, y, w, len(names)), "cutoff": float(cutoff),
           "fix_vecs": _embed([x["text"] for x in fixes]) if fixes else None, "fixes": fixes}
    if len(_classifiers) > 50:
        _classifiers.clear()
    _classifiers[key] = clf
    return clf


def classify(texts: list[str], prefs: dict) -> list[tuple[str | None, float]]:
    """For each text: (activity, how sure 0-1). Activity is None when not sure enough."""
    if not texts:
        return []
    clf = _classifier(prefs)
    X = _embed(texts)
    P = _predict(clf["model"], X)
    out = []
    for i, p in enumerate(P):
        if clf["fix_vecs"] is not None:
            sims = clf["fix_vecs"] @ X[i]
            j = int(np.argmax(sims))
            if sims[j] >= CORRECTION_MATCH:
                out.append((clf["fixes"][j]["activity"], float(sims[j])))
                continue
        k = int(p.argmax())
        out.append((clf["names"][k] if p[k] >= clf["cutoff"] else None, float(p[k])))
    return out


# ── The timeline ─────────────────────────────────────────────────────────────

def _add_silences(steps: list[tuple], silences: list[tuple[int, int]], now_ms: int) -> list[tuple]:
    """Time asleep is Away. Afterwards you are back where you were, until the next page or app says otherwise."""
    extra = []
    for start, end in silences:
        before = [s for s in steps if s[0] <= start]
        if not before:
            continue
        extra.append((start, AWAY, AWAY))
        if end < now_ms:
            extra.append((end, *before[-1][1:]))
    # At the same moment, the silence comes after what led to it and before what ended it.
    starts = {start for start, _ in silences}
    ranked = [(t, 0 if t in starts else 2, text, short) for t, text, short in steps]
    ranked += [(t, 1, text, short) for t, text, short in extra]
    return [(t, text, short) for t, _, text, short in sorted(ranked, key=lambda x: x[:2])]


def timeline(events: list[dict], prefs: dict, now_ms: int, silences: list[tuple[int, int]] = ()) -> list[dict]:
    """One entry per change of activity, oldest first. silences: stretches with no events at all."""
    events = sorted(({**e, "timestamp": _ms(e.get("timestamp"))} for e in events), key=lambda e: e["timestamp"])
    steps = []          # (time, text for the model, name to show if unsure)
    inputs = []         # times you typed, scrolled or clicked
    last_page = None
    for e in events:
        t, kind, d = e["timestamp"], e.get("event_type"), e.get("data") or {}
        if kind in PAGE_EVENTS:
            text, short = page_text(e)
            if short in SKIP_SITES or not text:
                continue
            last_page = (text, short)
            steps.append((t, text, short))
        elif kind == "WINDOW_BLURRED":
            steps.append((t, OUTSIDE, OUTSIDE))
        elif kind == "WINDOW_FOCUSED" and last_page:
            steps.append((t, *last_page))
        elif kind == "DESKTOP_ACTIVITY":
            app = d.get("app") or ""
            if d.get("away") or app in LOCKED_APPS:
                steps.append((t, AWAY, AWAY))
            elif app and app not in SKIP_APPS:
                steps.append((t, f"{app} (Mac app)", app))
        if kind in INPUT_EVENTS:
            inputs.append(t)
    if not steps:
        return []
    steps = _add_silences(steps, silences, now_ms)

    unique = [s for s in dict.fromkeys(text for _, text, _ in steps) if s not in (OUTSIDE, AWAY)]
    labels = dict(zip(unique, classify(unique, prefs)))
    segs: list[dict] = []
    for t, text, short in steps:
        if text in (OUTSIDE, AWAY):
            act, sure, unsure = text, 1.0, False
        else:
            act, sure = labels[text]
            unsure = act is None
            act = act or short
        if segs and segs[-1]["activity"] == act:
            segs[-1]["texts"].append(text)
            continue
        segs.append({"activity": act, "start": t, "texts": [text], "sure": sure, "unsure": unsure})
    for i, s in enumerate(segs):
        s["end"] = segs[i + 1]["start"] if i + 1 < len(segs) else now_ms

    # Back and forth for the same thing is one activity: short detours join the line before.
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
        # Typing is only seen in Chrome, so a pause is shown only for Chrome pages.
        in_chrome = s["activity"] not in (OUTSIDE, AWAY) and not all(t.endswith("(Mac app)") for t in s["texts"])
        idle_s = (s["end"] - last_input) / 1000 if in_chrome else 0
        texts = [t for t in dict.fromkeys(s["texts"]) if t not in (OUTSIDE, AWAY)]
        result.append({
            "activity": s["activity"],
            "start": s["start"], "end": s["end"],
            "minutes": round((s["end"] - s["start"]) / 60000, 1),
            "pausedMinutes": int(idle_s // 60) if idle_s >= PAUSE_S else 0,
            "away": s["activity"] == AWAY,
            "unsure": s["unsure"],      # showing a site or app name: tap to say what it was
            "example": texts[-1] if texts else "",   # what a correction will teach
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
