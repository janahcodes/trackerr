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
from pipeline import run_pipeline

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


@app.get("/health")
def health():
    return {"status": "ok"}
