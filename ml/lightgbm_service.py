"""
LightGBM Distraction Classifier Service
FastAPI service on port 8003.

Training: accepts labeled context features from DB
Inference: returns distraction probability [0, 1]

Feature set matches ContextFeatureBuilder output.
"""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import numpy as np
import os
import logging
import json
from datetime import datetime
from typing import Optional

import safe_file
import take_turns

logger = logging.getLogger(__name__)
app = FastAPI(title="Trackerr LightGBM Service")

MODEL_PATH = "models/lgbm_distraction.pkl"
FEATURE_ORDER_PATH = "models/feature_order.json"

# ── Attempt to load LightGBM ─────────────────────────────────────────────────
try:
    import lightgbm as lgb
    import pickle
    LGB_AVAILABLE = True
    logger.info("✅ LightGBM loaded")
except ImportError:
    LGB_AVAILABLE = False
    logger.warning("⚠️  LightGBM not installed — using fallback scoring")

model = None
feature_order = None


def load_model():
    global model, feature_order
    if not LGB_AVAILABLE:
        return
    if os.path.exists(MODEL_PATH):
        with open(MODEL_PATH, "rb") as f:
            model = pickle.load(f)
        logger.info("✅ LightGBM model loaded from disk")
    if os.path.exists(FEATURE_ORDER_PATH):
        with open(FEATURE_ORDER_PATH) as f:
            feature_order = json.load(f)


load_model()


# ── Schemas ───────────────────────────────────────────────────────────────────
class PredictRequest(BaseModel):
    features: dict[str, float]


class TrainRequest(BaseModel):
    samples: list[dict]     # [{features: {...}, label: 0.0|1.0}, ...]
    n_estimators: int = 500
    learning_rate: float = 0.05
    max_depth: int = 6


# ── FEATURE ORDER (must match training) ─────────────────────────────────────
DEFAULT_FEATURES = [
    "hour_of_day", "day_of_week",
    "time_since_first_event_s", "time_since_last_event_s",
    "window_event_density",
    "tab_switches_per_min", "url_changes_per_min", "nav_events_per_min",
    "tab_switches_total", "url_changes_total",
    "typing_wpm_avg", "typing_duration_s", "typing_rate",
    "keystroke_count", "typing_sessions",
    "clicks_per_min", "scroll_depth_max", "media_playing",
    "text_selections", "text_copies", "form_submissions",
    "searches_per_min", "engagement_score",
    "is_idle", "idle_state_changes", "extended_idle_count",
    "window_blur_count", "avg_event_gap_s", "max_event_gap_s",
    "unique_domains", "on_task_page_ratio", "off_task_page_ratio", "task_match_mean",
    "domain_switches",
    "decayed_activity_score",
    "task_continuity_score", "titles_matching_task",
    "distraction_sensitivity_multiplier",
]


# ── POST /predict ─────────────────────────────────────────────────────────────
@app.post("/predict")
def predict(req: PredictRequest):
    features = req.features
    order = feature_order or DEFAULT_FEATURES

    if model is not None and LGB_AVAILABLE:
        try:
            x = np.array([[features.get(f, 0.0) for f in order]], dtype=np.float32)
            prob = float(model.predict(x)[0])
            return {"distraction_probability": prob, "source": "lightgbm"}
        except Exception as e:
            logger.error(f"LightGBM predict error: {e}")

    # Heuristic fallback
    prob = _heuristic(features)
    return {"distraction_probability": prob, "source": "heuristic"}


def _heuristic(f: dict) -> float:
    multiplier = f.get("distraction_sensitivity_multiplier", 1.0)
    # Away from the computer for 3 minutes or more.
    if f.get("system_idle_s", 0) >= 180:
        return max(0.0, min(1.0, 0.8 * multiplier))
    # Outside Chrome without the Mac helper: unknown, so stay in the middle.
    if not f.get("desktop_active") and not f.get("chrome_focused", 1) and f.get("outside_chrome_s", 0) >= 60:
        return 0.4
    # The Mac helper says you are outside the browser: the app and idle time decide.
    if f.get("desktop_active") and not f.get("desktop_in_browser"):
        if f.get("desktop_away"):
            score = 0.8
        elif f.get("desktop_distraction_app"):
            score = 0.85
        elif f.get("desktop_work_app"):
            score = 0.1
        else:
            score = 0.35
        return max(0.0, min(1.0, score * multiplier))
    score = 0.0
    score += min(0.30, f.get("tab_switches_per_min", 0) * 0.10)
    score += f.get("off_task_page_ratio", 0) * 0.35
    score += (1.0 - f.get("on_task_page_ratio", 0)) * 0.10
    score += f.get("is_idle", 0) * 0.20
    score += (1.0 - f.get("task_continuity_score", 0.5)) * 0.15
    score -= f.get("typing_rate", 0) * 0.10
    score -= f.get("engagement_score", 0) * 0.10
    return max(0.0, min(1.0, score * multiplier))


# ── POST /train ───────────────────────────────────────────────────────────────
@app.post("/train")
def train(req: TrainRequest):
    if not LGB_AVAILABLE:
        raise HTTPException(500, "LightGBM not installed")

    import lightgbm as lgb
    import pickle

    samples = req.samples
    if len(samples) < 10:
        raise HTTPException(400, "Need at least 10 labeled samples to train")

    order = feature_order or DEFAULT_FEATURES
    X = np.array([[s["features"].get(f, 0.0) for f in order] for s in samples], dtype=np.float32)
    y = np.array([s["label"] for s in samples], dtype=np.float32)

    lgb_model = lgb.LGBMClassifier(
        n_estimators=req.n_estimators,
        learning_rate=req.learning_rate,
        max_depth=req.max_depth,
        num_leaves=31,
        feature_fraction=0.8,
        bagging_fraction=0.8,
        bagging_freq=5,
        min_child_samples=5,
        class_weight="balanced",
        random_state=42,
        verbose=-1,
    )
    lgb_model.fit(X, y)

    os.makedirs("models", exist_ok=True)
    with open(MODEL_PATH, "wb") as f:
        pickle.dump(lgb_model, f)

    # Save feature order
    with open(FEATURE_ORDER_PATH, "w") as f:
        json.dump(order, f)

    global model
    model = lgb_model

    # Feature importance
    importance = dict(zip(order, lgb_model.feature_importances_.tolist()))
    top = sorted(importance.items(), key=lambda x: x[1], reverse=True)[:10]

    return {
        "ok": True,
        "samples": len(samples),
        "trainedAt": datetime.now().isoformat(),
        "topFeatures": top
    }


# ── PERSONAL MODELS: learned from each person's own labels ───────────────────
# Labels come from "right / wrong" feedback on scores and from answers after time away.
# A person's model is used only after it beats the starter rules on labels it did not train on.
USER_DIR = "models/users"
MIN_LABELS = 30      # fewer than this is too little to learn from or to test fairly
MIN_PER_CLASS = 5    # needs examples of both focused and distracted
# Left out of personal models: a setting, not behaviour.
NOT_LEARNED = {"distraction_sensitivity_multiplier"}
READABLE = {
    "domain_learned_rate": "the site you were on", "activity_learned_rate": "what you were doing", "app_learned_rate": "the app you were in",
    "system_idle_s": "time without keyboard or mouse", "desktop_idle_s": "time without keyboard or mouse",
    "tab_switches_per_min": "switching tabs", "typing_rate": "typing", "keystroke_count": "typing",
    "outside_chrome_s": "time outside Chrome", "media_playing": "playing media",
    "task_continuity_score": "how well pages match your task",
    "off_task_page_ratio": "pages unrelated to your task", "on_task_page_ratio": "pages that match your task",
    "task_match_mean": "how well pages match your task", "engagement_score": "scrolling and clicking",
    "desktop_work_app": "one of your work apps", "desktop_distraction_app": "one of your distraction apps",
    "hour_of_day": "the time of day", "unique_domains": "how many sites you visited",
    "decayed_activity_score": "how active you were just now", "time_since_first_event_s": "how long you had been going",
    "avg_event_gap_s": "pauses between actions", "max_event_gap_s": "pauses between actions",
    "chrome_focused": "whether Chrome was in front", "url_changes_per_min": "changing pages",
    "clicks_per_min": "clicking", "scroll_depth_max": "scrolling", "searches_per_min": "searching",
    "time_since_last_event_s": "time since your last action", "window_event_density": "how busy you were",
}
for _w, _words in {"1m": "in the last minute", "5m": "in the last 5 minutes", "15m": "in the last 15 minutes", "60m": "in the last hour"}.items():
    READABLE.update({f"tab_switches_per_min_{_w}": f"switching tabs {_words}", f"keystrokes_per_min_{_w}": f"typing {_words}",
                     f"active_share_{_w}": f"how much of the time you were active {_words}", f"events_per_min_{_w}": f"how busy you were {_words}",
                     f"url_changes_per_min_{_w}": f"changing pages {_words}", f"clicks_per_min_{_w}": f"clicking {_words}",
                     f"unique_domains_{_w}": f"how many sites you visited {_words}", f"domain_switches_{_w}": f"jumping between sites {_words}"})
READABLE.update({"tab_switches_per_min_change": "switching tabs more or less than usual just now",
                 "keystrokes_per_min_change": "typing more or less than usual just now",
                 "active_share_change": "being more or less active than usual just now",
                 "events_per_min_change": "being busier or quieter than usual just now"})


class UserSample(BaseModel):
    features: dict[str, float]
    domain: str = ""
    app: str = ""
    activity: str = ""
    label: float          # 1 = distracted, 0 = focused
    starterDistracted: Optional[bool] = None


class UserTrainRequest(BaseModel):
    userId: str
    samples: list[UserSample]


def _rates(samples: list, key: str) -> dict:
    """How often each site or app was labelled distracting, smoothed toward 0.5."""
    counts: dict[str, list] = {}
    for s in samples:
        name = (getattr(s, key) or "").lower()
        if name:
            c = counts.setdefault(name, [0, 0])
            c[0] += s.label
            c[1] += 1
    return {k: (d + 1) / (n + 2) for k, (d, n) in counts.items()}


def _row(features: dict, domain: str, app: str, rates: dict, order: list, activity: str = "") -> list:
    f = dict(features)
    f["domain_learned_rate"] = rates["domain"].get((domain or "").lower(), 0.5)
    f["app_learned_rate"] = rates["app"].get((app or "").lower(), 0.5)
    f["activity_learned_rate"] = rates["activity"].get((activity or "").lower(), 0.5)
    return [float(f.get(k, 0.0)) for k in order]


def _fit(samples: list, order: list):
    rates = {"domain": _rates(samples, "domain"), "app": _rates(samples, "app"), "activity": _rates(samples, "activity")}
    X = np.array([_row(s.features, s.domain, s.app, rates, order, s.activity) for s in samples], dtype=np.float32)
    y = np.array([s.label for s in samples])
    m = lgb.LGBMClassifier(n_estimators=150, learning_rate=0.05, num_leaves=15, min_child_samples=3,
                           class_weight="balanced", random_state=42, verbose=-1)
    m.fit(X, y)
    return m, rates


def _paths(user_id: str):
    safe = "".join(ch for ch in user_id if ch.isalnum() or ch == "-")
    return f"{USER_DIR}/{safe}.pkl", f"{USER_DIR}/{safe}.json"


def _balanced_accuracy(truth, pred) -> float:
    from sklearn.metrics import balanced_accuracy_score
    return float(balanced_accuracy_score(truth, pred))


@app.post("/train_user")
def train_user(req: UserTrainRequest):
    return take_turns.newest_wins(req.userId, len(req.samples), lambda: status(req.userId), lambda: _train_user(req))


def _train_user(req: UserTrainRequest) -> dict:
    """Train one person's model and test it fairly against the starter rules (4-fold cross-validation)."""
    import pickle
    from sklearn.model_selection import StratifiedKFold

    samples = req.samples
    distracted = sum(1 for s in samples if s.label >= 0.5)
    focused = len(samples) - distracted
    status = {"labels": len(samples), "distracted": distracted, "focused": focused,
              "needed": MIN_LABELS, "active": False, "trainedAt": datetime.now().isoformat()}
    pkl, meta = _paths(req.userId)
    os.makedirs(USER_DIR, exist_ok=True)
    if not LGB_AVAILABLE or len(samples) < MIN_LABELS or min(distracted, focused) < MIN_PER_CLASS:
        status["reason"] = "collecting labels"
        safe_file.save(meta, lambda f: f.write(json.dumps(status).encode()))
        return status

    order = sorted({k for s in samples for k in s.features} - NOT_LEARNED) + ["domain_learned_rate", "app_learned_rate", "activity_learned_rate"]
    y = np.array([int(s.label >= 0.5) for s in samples])
    model_pred, starter_pred, truth = [], [], []
    for train_idx, test_idx in StratifiedKFold(n_splits=4, shuffle=True, random_state=42).split(np.zeros(len(y)), y):
        train = [samples[i] for i in train_idx]
        m, rates = _fit(train, order)  # site and app rates come from the training part only
        for i in test_idx:
            s = samples[i]
            p = m.predict_proba(np.array([_row(s.features, s.domain, s.app, rates, order, s.activity)], dtype=np.float32))[0][1]
            model_pred.append(int(p > 0.5))
            starter_pred.append(int(bool(s.starterDistracted)))
            truth.append(y[i])
    status["modelAccuracy"] = round(_balanced_accuracy(truth, model_pred), 3)
    status["starterAccuracy"] = round(_balanced_accuracy(truth, starter_pred), 3)
    status["active"] = status["modelAccuracy"] > status["starterAccuracy"]
    status["reason"] = "your model is better" if status["active"] else "starter rules are still better"

    m, rates = _fit(samples, order)
    safe_file.save(pkl, lambda f: pickle.dump({"model": m, "rates": rates, "order": order}, f))
    status["topFeatures"] = [READABLE.get(k, k) for k, _ in
                             sorted(zip(order, m.feature_importances_.tolist()), key=lambda x: -x[1])[:5]]
    safe_file.save(meta, lambda f: f.write(json.dumps(status).encode()))
    _personal.pop(req.userId, None)
    return status


_personal: dict = {}


def _load_personal(user_id: str):
    if user_id in _personal:
        return _personal[user_id]
    pkl, meta = _paths(user_id)
    found = None
    if os.path.exists(pkl) and os.path.exists(meta) and json.load(open(meta)).get("active"):
        import pickle
        found = pickle.load(open(pkl, "rb"))
    _personal[user_id] = found
    return found


class PersonalPredictRequest(BaseModel):
    userId: str
    features: dict[str, float]
    domain: str = ""
    app: str = ""
    activity: str = ""


@app.post("/predict_user")
def predict_user(req: PersonalPredictRequest):
    """The person's own model if it is active, otherwise the starter rules."""
    bundle = _load_personal(req.userId)
    if bundle is None:
        return {"distraction_probability": _heuristic(req.features), "source": "starter", "reasons": []}
    order = bundle["order"]
    x = np.array([_row(req.features, req.domain, req.app, {"activity": {}, **bundle["rates"]}, order, req.activity)], dtype=np.float32)
    prob = float(bundle["model"].predict_proba(x)[0][1])
    contrib = bundle["model"].booster_.predict(x, pred_contrib=True)[0][:-1]  # what pushed this score up or down
    sign = 1 if prob > 0.5 else -1
    top = [order[i] for i in np.argsort(-sign * contrib)[:2] if sign * contrib[i] > 0]
    return {"distraction_probability": prob, "source": "personal",
            "reasons": list(dict.fromkeys(READABLE.get(k, k.replace("_", " ")) for k in top))}


@app.delete("/user/{user_id}")
def delete_user(user_id: str):
    """Remove a person's own model, when they delete their account."""
    removed = 0
    for path in _paths(user_id):
        if os.path.exists(path):
            os.remove(path); removed += 1
    return {"removed": removed}


@app.get("/status/{user_id}")
def status(user_id: str):
    _, meta = _paths(user_id)
    if not os.path.exists(meta):
        return {"labels": 0, "needed": MIN_LABELS, "active": False, "reason": "collecting labels"}
    return json.load(open(meta))


# ── GET /model-info ───────────────────────────────────────────────────────────
@app.get("/model-info")
def model_info():
    return {
        "loaded": model is not None,
        "lgbmAvailable": LGB_AVAILABLE,
        "modelPath": MODEL_PATH,
        "featureCount": len(feature_order or DEFAULT_FEATURES),
        "source": "lightgbm" if model else "heuristic"
    }


@app.get("/health")
def health():
    return {"status": "ok", "model_loaded": model is not None}
