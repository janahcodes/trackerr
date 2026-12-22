"""What part of the task you are on, as a short list (one line per change of activity),
and your corrections, which teach the activity model."""
import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.config import settings
from app.database import get_db
from app.models import Session, UserPreferences

router = APIRouter()
MAX_EXAMPLES = 300


async def _builder(path: str, user_id: str):
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.get(f"{settings.CONTEXT_BUILDER_URL}{path}", params={"user_id": user_id})
            r.raise_for_status()
            return r.json()
    except httpx.HTTPError:
        raise HTTPException(503, "Activity model is starting, try again in a moment")


@router.get("/list")
async def activity_list(current_user=Depends(get_current_user)):
    return await _builder("/activities", current_user.id)


@router.get("/session/{session_id}")
async def session_activity(session_id: str, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    r = await db.execute(select(Session).where(Session.id == session_id, Session.user_id == current_user.id))
    if not r.scalar_one_or_none():
        raise HTTPException(404, "Session not found")
    return await _builder(f"/activity/{session_id}", current_user.id)


class Correction(BaseModel):
    example: str    # the page title and site, or the app, that was named wrong
    activity: str   # what you were really doing


@router.post("/correct")
async def correct(body: Correction, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    activity, example = body.activity.strip()[:40], body.example.strip()[:300]
    if not activity or not example:
        raise HTTPException(422, "Activity and example are needed")
    r = await db.execute(select(UserPreferences).where(UserPreferences.user_id == current_user.id))
    p = r.scalar_one_or_none()
    if not p:
        p = UserPreferences(user_id=current_user.id)
        db.add(p)
    data = dict(p.profile_data or {})
    examples = [x for x in data.get("activityExamples", []) if x.get("text") != example]
    data["activityExamples"] = (examples + [{"text": example, "activity": activity}])[-MAX_EXAMPLES:]
    # A new name becomes one of your activities.
    if "activities" not in data:
        data["activities"] = (await _builder("/activities", current_user.id))["activities"]
    if activity.lower() not in {a["name"].lower() for a in data["activities"]}:
        data["activities"] = data["activities"] + [{"name": activity, "description": example}]
    p.profile_data = data
    await db.flush()
    return {"ok": True, "examples": len(data["activityExamples"])}
