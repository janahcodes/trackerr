from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from pydantic import BaseModel
from typing import Any
import httpx
from app.core.config import settings
from app.database import get_db, AsyncSessionLocal
from app.models import TrainingLabel, FocusState, Session
from app.core.auth import get_current_user

router = APIRouter()

class SaveLabelsReq(BaseModel):
    labels: list[dict[str, Any]]

@router.get("/unlabeled")
async def get_unlabeled(limit: int = 200, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    r = await db.execute(
        select(FocusState, Session).join(Session, FocusState.session_id == Session.id)
        .where(Session.user_id == current_user.id, FocusState.context_snapshot.isnot(None))
        .order_by(desc(FocusState.timestamp)).limit(limit)
    )
    return [{"focusStateId": fs.id, "sessionId": fs.session_id, "userId": fs.user_id, "task": s.task,
             "contextSnapshot": fs.context_snapshot, "existingLabel": fs.final_score} for fs, s in r.all()]

@router.get("/labels")
async def get_labels(db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    r = await db.execute(select(TrainingLabel).where(TrainingLabel.user_id == current_user.id))
    return [{"features": l.context_features, "label": l.label} for l in r.scalars().all()]

@router.post("/labels")
async def save_labels(body: SaveLabelsReq, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    records = [TrainingLabel(session_id=item.get("sessionId"), user_id=current_user.id,
                              context_features=item.get("features", {}), label=float(item["label"]),
                              label_source=item.get("label_source", "llm70b")) for item in body.labels]
    db.add_all(records)
    await db.flush()
    return {"saved": len(records)}


# ── Labels from you, and your own model ─────────────────────────────────────
# Each label is a score you marked right or wrong, or your answer after time away.
# They train a model for you alone; it takes over only once it beats the starter rules.

def label_from_focus_state(fs: FocusState, distracted: bool, source: str) -> TrainingLabel | None:
    snap = fs.context_snapshot or {}
    if not snap.get("features"):
        return None  # scored before snapshots were saved: nothing to learn from
    return TrainingLabel(
        session_id=fs.session_id, user_id=fs.user_id, label=1.0 if distracted else 0.0, label_source=source,
        context_features={"features": snap["features"], "domain": snap.get("domain", ""), "app": snap.get("app", ""),
                          "starterDistracted": snap.get("starterDistracted")},
    )


async def retrain(user_id: str):
    """Sends all of one person's labels to the model service, which trains and tests their model."""
    async with AsyncSessionLocal() as db:
        r = await db.execute(select(TrainingLabel).where(TrainingLabel.user_id == user_id,
                                                         TrainingLabel.label_source.in_(["feedback", "away"])))
        samples = [{**(l.context_features or {}), "label": l.label} for l in r.scalars().all()]
    async with httpx.AsyncClient(timeout=60) as client:
        await client.post(f"{settings.LGBM_URL}/train_user", json={"userId": user_id, "samples": samples})


class FeedbackReq(BaseModel):
    sessionId: str
    distracted: bool  # what you were really doing at the latest score


@router.post("/feedback")
async def feedback(body: FeedbackReq, bg: BackgroundTasks, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    r = await db.execute(select(FocusState).join(Session, FocusState.session_id == Session.id)
                         .where(Session.id == body.sessionId, Session.user_id == current_user.id)
                         .order_by(desc(FocusState.timestamp)).limit(1))
    fs = r.scalar_one_or_none()
    if not fs:
        raise HTTPException(404, "No score to label yet")
    label = label_from_focus_state(fs, body.distracted, "feedback")
    if not label:
        raise HTTPException(409, "This score cannot be labelled")
    db.add(label)
    await db.flush()
    bg.add_task(retrain, current_user.id)
    return {"ok": True}


@router.get("/status")
async def status(current_user=Depends(get_current_user)):
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            return (await client.get(f"{settings.LGBM_URL}/status/{current_user.id}")).json()
    except httpx.HTTPError:
        return {"labels": 0, "needed": 30, "active": False, "reason": "model service unavailable"}
