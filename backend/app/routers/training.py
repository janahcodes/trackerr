from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from pydantic import BaseModel
from typing import Any
from app.database import get_db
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
