from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc
from datetime import datetime, timezone, timedelta
from app.database import get_db
from app.models import Session, Event, FocusState
from app.core.auth import get_current_user

router = APIRouter()

@router.get("/overview")
async def overview(days: int = Query(7, ge=1, le=90), db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    since = datetime.utcnow() - timedelta(days=days)
    tc = await db.execute(select(func.count(Session.id)).where(Session.user_id == current_user.id, Session.started_at >= since))
    af = await db.execute(select(func.avg(FocusState.focus_score)).join(Session, FocusState.session_id == Session.id).where(Session.user_id == current_user.id, Session.started_at >= since))
    dc = await db.execute(select(func.count(FocusState.id)).join(Session, FocusState.session_id == Session.id).where(Session.user_id == current_user.id, FocusState.is_distracted == True, Session.started_at >= since))
    ec = await db.execute(select(func.count(Event.id)).where(Event.user_id == current_user.id, Event.timestamp >= since))
    # Total focus time = sum of completed-session durations (seconds)
    fs = await db.execute(select(
        func.coalesce(func.sum(func.extract('epoch', Session.ended_at - Session.started_at)), 0)
    ).where(Session.user_id == current_user.id, Session.started_at >= since, Session.ended_at.isnot(None)))
    total_focus_seconds = int(fs.scalar() or 0)
    # Extract scalars once — calling .scalar() twice on the same Result consumes
    # the cursor on the first call and returns None on the second, causing TypeError.
    tc_val = tc.scalar() or 0
    af_val = af.scalar()
    dc_val = dc.scalar() or 0
    ec_val = ec.scalar() or 0
    return {
        "totalSessions": tc_val,
        "avgFocusScore": round(float(af_val), 3) if af_val is not None else None,
        "totalDistractions": dc_val,
        "totalEvents": ec_val,
        "totalFocusSeconds": total_focus_seconds,
        "periodDays": days,
    }

@router.get("/top-sites")
async def top_sites(days: int = Query(7), limit: int = 10, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    since = datetime.utcnow() - timedelta(days=days)
    r = await db.execute(select(Event.domain, func.count(Event.id).label("count")).where(Event.user_id == current_user.id, Event.timestamp >= since, Event.domain.isnot(None)).group_by(Event.domain).order_by(desc("count")).limit(limit))
    return [{"domain": row.domain, "eventCount": row.count} for row in r.all()]

@router.get("/daily-trend")
async def daily_trend(days: int = Query(14), db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    since = datetime.utcnow() - timedelta(days=days)
    r = await db.execute(select(
        func.date_trunc('day', Session.started_at).label("day"),
        func.count(Session.id).label("sessions"),
        func.avg(Session.focus_score_avg).label("avg_focus"),
        func.coalesce(func.sum(func.extract('epoch', Session.ended_at - Session.started_at)), 0).label("focus_secs"),
    ).where(Session.user_id == current_user.id, Session.started_at >= since, Session.ended_at.isnot(None)).group_by("day").order_by("day"))
    return [{
        "date": row.day.strftime("%Y-%m-%d") if row.day else None,
        "sessions": row.sessions,
        "avgFocusScore": round(float(row.avg_focus), 3) if row.avg_focus else None,
        "totalFocusSeconds": int(row.focus_secs or 0),
    } for row in r.all()]

@router.get("/distraction-patterns")
async def distraction_patterns(days: int = Query(14), db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    since = datetime.utcnow() - timedelta(days=days)
    r = await db.execute(select(func.extract('hour', FocusState.timestamp).label("hour"), func.count(FocusState.id).label("count")).join(Session, FocusState.session_id == Session.id).where(Session.user_id == current_user.id, FocusState.is_distracted == True, FocusState.timestamp >= since).group_by("hour").order_by("hour"))
    return {"byHour": [{"hour": int(row.hour), "count": row.count} for row in r.all()]}

@router.get("/focus-timeline/{session_id}")
async def focus_timeline(session_id: str, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    r = await db.execute(select(FocusState).join(Session, FocusState.session_id == Session.id).where(FocusState.session_id == session_id, Session.user_id == current_user.id).order_by(FocusState.timestamp))
    return [{"timestamp": s.timestamp.isoformat(), "focusScore": s.focus_score, "isDistracted": s.is_distracted, "intent": s.intent, "explanation": s.explanation} for s in r.scalars().all()]
