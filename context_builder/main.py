"""
Context Builder Service — FastAPI
Layer 1: Converts raw event logs into structured behavioral state
This is where 70% of the intelligence lives.

Runs as a separate service on port 8001.
Called by the main backend after event batches arrive.
"""
from fastapi import FastAPI
from pydantic import BaseModel
from typing import Any, Optional
import asyncio
import logging
from datetime import datetime, timezone

from features import ContextFeatureBuilder
from pipeline import run_pipeline, fetch_recent_events, fetch_silences, fetch_user_preferences
import activity as activity_model

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Trackerr Context Builder", version="1.0.0")
feature_builder = ContextFeatureBuilder()


class AnalyzeRequest(BaseModel):
    session_id: str
    user_id: str
    latest_data: dict[str, Any] = {}


@app.post("/analyze")
async def analyze(req: AnalyzeRequest):
    """
    Main pipeline entry point.
    1. Fetch recent events from DB
    2. Build context features
    3. Run ML models in parallel
    4. Fuse scores
    5. Store FocusState
    6. Return result
    """
    result = await run_pipeline(req.session_id, req.user_id, req.latest_data)
    return result


@app.get("/activity/{session_id}")
async def session_activity(session_id: str, user_id: str, end_ms: int | None = None):
    """The session as a short list of activities: one line per change.
    end_ms: when the session ended, so its last line stops there instead of running until now."""
    now = end_ms or int(datetime.now(timezone.utc).timestamp() * 1000)
    events, prefs, (silences, now) = await asyncio.gather(
        fetch_recent_events(session_id, limit=20000, types=activity_model.TIMELINE_EVENTS),
        fetch_user_preferences(user_id), fetch_silences(session_id, activity_model.SILENCE_S, now))
    return {"timeline": await asyncio.to_thread(activity_model.timeline, events, prefs, now, silences),
            "activities": [a["name"] for a in activity_model.activities_for(prefs)]}


@app.get("/activities")
async def activity_list(user_id: str):
    return {"activities": activity_model.activities_for(await fetch_user_preferences(user_id)),
            "defaults": activity_model.DEFAULT_ACTIVITIES}


@app.get("/health")
def health():
    return {"status": "ok"}
