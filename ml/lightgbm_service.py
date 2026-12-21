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
    "unique_domains", "productive_domain_ratio", "distraction_domain_ratio",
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
    score += f.get("distraction_domain_ratio", 0) * 0.35
    score += (1.0 - f.get("productive_domain_ratio", 0)) * 0.10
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
