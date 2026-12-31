from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func
from pydantic import BaseModel
from datetime import datetime, timezone, timedelta
from typing import Optional, Any
from app.database import get_db
from app.models import Session, FocusState, Event
from app.core.auth import get_current_user
from app.core.session_time import asleep_per_session, end_time, start_time

router = APIRouter()

ZOMBIE_AFTER = timedelta(hours=12)  # any "active" session older than this is treated as abandoned

async def _close(db: AsyncSession, s: Session, forgotten: bool = False):
    """End a session that is still active. Stopping one twice does not move its end."""
    if s.is_active or s.ended_at is None:
        last = await db.scalar(select(func.max(Event.timestamp)).where(Event.session_id == s.id))
        s.ended_at = end_time(datetime.utcnow(), s.started_at, last, forgotten)
    s.is_active = False
    s.focus_score_avg = await db.scalar(select(func.avg(FocusState.focus_score)).where(FocusState.session_id == s.id))

async def _autoclose_zombies(db: AsyncSession, user_id: str):
    """Close any session marked active that's been running suspiciously long."""
    # `started_at` column is timezone-naive (`DateTime` not `DateTime(timezone=True)`),
    # so cutoff must also be naive UTC to make the comparison work in Postgres.
    cutoff = datetime.utcnow() - ZOMBIE_AFTER
    try:
        r = await db.execute(select(Session).where(
            Session.user_id == user_id, Session.is_active == True, Session.started_at < cutoff
        ))
        for s in r.scalars().all():
            await _close(db, s, forgotten=True)
    except Exception:
        # Never let cleanup break the actual request
        pass

class StartReq(BaseModel):
    task: str = ""
    description: str = ""
    at: int | None = None   # the browser's clock in milliseconds, the same clock its events use

@router.post("/start")
async def start_session(body: StartReq, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    r = await db.execute(select(Session).where(Session.user_id == current_user.id, Session.is_active == True))
    for old in r.scalars().all():
        await _close(db, old, forgotten=True)
    s = Session(user_id=current_user.id, task=body.task or "Focus Session", description=body.description, is_active=True,
                started_at=start_time(datetime.utcnow(), body.at))
    db.add(s)
    await db.flush()
    # Explicit Z suffix so the browser parses it as UTC, otherwise it'll be read as local time
    return {"sessionId": s.id, "task": s.task, "startedAt": s.started_at.isoformat() + "Z"}

@router.post("/{session_id}/stop")
async def stop_session(session_id: str, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    r = await db.execute(select(Session).where(Session.id == session_id, Session.user_id == current_user.id))
    s = r.scalar_one_or_none()
    if not s: raise HTTPException(404, "Not found")
    await _close(db, s)
    return {"ok": True}

@router.post("/stop-all")
async def stop_all_active(db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    """Stop every still-active session for this user. Useful for cleaning up zombies."""
    r = await db.execute(select(Session).where(Session.user_id == current_user.id, Session.is_active == True))
    stopped = 0
    for s in r.scalars().all():
        await _close(db, s, forgotten=True)
        stopped += 1
    return {"ok": True, "stopped": stopped}

@router.get("/active")
async def get_active(db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    await _autoclose_zombies(db, current_user.id)
    r = await db.execute(select(Session).where(Session.user_id == current_user.id, Session.is_active == True).order_by(desc(Session.started_at)))
    s = r.scalars().first()
    return await _ser_with_count(db, s, await _asleep(db, [s])) if s else None

@router.get("")
async def list_sessions(limit: int = 20, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    await _autoclose_zombies(db, current_user.id)
    r = await db.execute(select(Session).where(Session.user_id == current_user.id).order_by(desc(Session.started_at)).limit(limit))
    sessions = r.scalars().all()
    asleep = await _asleep(db, sessions)
    return [await _ser_with_count(db, s, asleep) for s in sessions]

async def _asleep(db: AsyncSession, sessions: list[Session]) -> dict:
    """Seconds asleep per session, only for sessions with any. All of them belong to one user."""
    if not sessions:
        return {}
    q = asleep_per_session(sessions[0].user_id, datetime.utcnow(), [s.id for s in sessions])
    return {sid: float(seconds) for sid, seconds in (await db.execute(select(q.c.session_id, q.c.seconds))).all()}

async def _ser_with_count(db: AsyncSession, s: Session, asleep: dict) -> dict:
    """Like _ser but ensures totalEvents reflects the actual events table (in case the
    counter was never updated, e.g. for older zombie sessions)."""
    base = _ser(s, asleep)
    if not (s.total_events and s.total_events > 0):
        c = await db.execute(select(func.count(Event.id)).where(Event.session_id == s.id))
        base["totalEvents"] = int(c.scalar() or 0)
    return base

@router.get("/{session_id}")
async def get_session(session_id: str, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    # INTERNAL service callers (e.g. context-builder) are trusted — skip user_id filter
    q = select(Session).where(Session.id == session_id)
    if current_user.id != "internal":
        q = q.where(Session.user_id == current_user.id)
    r = await db.execute(q)
    s = r.scalar_one_or_none()
    if not s: raise HTTPException(404, "Not found")
    return _ser(s, await _asleep(db, [s]))

@router.get("/{session_id}/focus")
async def get_focus(session_id: str, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    owned = await db.scalar(select(Session.id).where(Session.id == session_id, Session.user_id == current_user.id))
    if not owned: raise HTTPException(404, "Not found")
    r = await db.execute(select(FocusState).where(FocusState.session_id == session_id).order_by(desc(FocusState.timestamp)).limit(1))
    fs = r.scalar_one_or_none()
    if not fs:
        return {"focusScore": None, "isDistracted": False, "intent": "unknown", "explanation": "No data yet"}
    return {
        "focusScore": fs.focus_score, "finalScore": fs.final_score,
        "isDistracted": fs.is_distracted, "intent": fs.intent,
        "explanation": fs.explanation, "confidence": fs.llm_confidence,
        "taskAlignment": fs.task_alignment, "lightgbmScore": fs.lightgbm_score,
        "embeddingAlignment": fs.embedding_alignment,
        "timestamp": fs.timestamp.isoformat() if fs.timestamp else None,
        "model": (fs.context_snapshot or {}).get("model", "starter"),
        # This moment judged on its own, before smoothing over the last minute.
        "rawFocusScore": 1 - (fs.context_snapshot or {}).get("rawScore", fs.final_score or 0),
        "rawIsDistracted": (fs.context_snapshot or {}).get("rawDistracted", fs.is_distracted),
    }

@router.patch("/{session_id}/notes")
async def update_notes(session_id: str, body: dict[str, Any], db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    """Save session notes from the sidepanel. Notes are appended to the session description
    under a [Session Notes] marker so the pipeline can use them for distraction detection."""
    r = await db.execute(select(Session).where(Session.id == session_id, Session.user_id == current_user.id))
    s = r.scalar_one_or_none()
    if not s: raise HTTPException(404, "Not found")
    notes = (body.get("notes") or "").strip()
    sep = "\n\n[Session Notes]\n"
    base_desc = (s.description or "")
    if sep in base_desc:
        base_desc = base_desc.split(sep)[0].rstrip()
    s.description = (base_desc + sep + notes) if notes else base_desc
    await db.flush()
    return {"ok": True}

@router.post("/{session_id}/focus-state")
async def store_focus_state(session_id: str, body: dict[str, Any], db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    if current_user.id != "internal":
        raise HTTPException(403, "Only the scoring service can save focus states")
    r = await db.execute(select(Session).where(Session.id == session_id))
    s = r.scalar_one_or_none()
    if not s: raise HTTPException(404, "Not found")
    fs = FocusState(
        session_id=session_id, user_id=body.get("userId") or s.user_id,
        timestamp=datetime.utcnow(),  # explicit naive UTC so analytics queries find recent rows
        final_score=float(body.get("finalScore", 0.5)),
        focus_score=float(body.get("focusScore", 0.5)),
        is_distracted=bool(body.get("isDistracted", False)),
        lightgbm_score=body.get("lightgbmScore"),
        embedding_alignment=body.get("embeddingAlignment"),
        llm_intent_alignment=body.get("llmIntentAlignment"),
        intent=body.get("intent"), explanation=body.get("explanation"),
        llm_confidence=body.get("confidence"), task_alignment=body.get("taskAlignment"),
        context_snapshot=body.get("contextSnapshot"),
    )
    db.add(fs)
    if body.get("isDistracted"):
        s.distraction_count = (s.distraction_count or 0) + 1
    await db.flush()
    return {"ok": True, "id": fs.id}

def _utc_iso(dt):
    """Treat a naive datetime as UTC and emit an ISO string with `Z` suffix the browser parses correctly."""
    if dt is None: return None
    if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

def _ser(s: Session, asleep: dict) -> dict:
    now = datetime.utcnow()
    started_naive = s.started_at
    ended_naive = s.ended_at
    if started_naive and started_naive.tzinfo is not None:
        started_naive = started_naive.astimezone(timezone.utc).replace(tzinfo=None)
    if ended_naive and ended_naive.tzinfo is not None:
        ended_naive = ended_naive.astimezone(timezone.utc).replace(tzinfo=None)
    dur = (
        int((ended_naive - started_naive).total_seconds()) if started_naive and ended_naive
        else (int((now - started_naive).total_seconds()) if started_naive and s.is_active else None)
    )
    if dur is not None:
        dur = max(0, int(dur - asleep.get(s.id, 0)))   # time asleep is not session time
    return {
        "id": s.id, "sessionId": s.id, "task": s.task, "description": s.description,
        "isActive": s.is_active,
        "startedAt": _utc_iso(started_naive),
        "endedAt": _utc_iso(ended_naive),
        "durationSeconds": dur, "totalEvents": s.total_events,
        "focusScoreAvg": s.focus_score_avg, "distractionCount": s.distraction_count,
    }
