from fastapi import APIRouter, Depends, BackgroundTasks, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func
from pydantic import BaseModel, Field
from typing import Any
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse
import httpx, logging

from app.database import get_db
from app.models import Event, Session, FocusState
from app.routers.training import label_from_focus_state, retrain
from app.core.auth import get_current_user
from app.core.config import settings
from app.core.day import to_ms
from app.core.websocket_manager import ws_manager

router = APIRouter()
logger = logging.getLogger(__name__)

class RawEvent(BaseModel):
    eventType: str
    sessionId: str | None = None
    userId: str | None = None
    timestamp: int = Field(default_factory=lambda: int(datetime.now(timezone.utc).timestamp() * 1000))
    data: dict[str, Any] = {}

class EventBatch(BaseModel):
    events: list[RawEvent]

@router.post("/batch")
async def ingest_batch(batch: EventBatch, bg: BackgroundTasks, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    if not batch.events:
        return {"ok": True, "processed": 0}

    # Pre-validate session IDs so a stale id from the extension doesn't FK-violate the whole batch
    incoming_sids = {raw.sessionId for raw in batch.events if raw.sessionId}
    valid_sids: set = set()
    if incoming_sids:
        r = await db.execute(select(Session.id).where(Session.id.in_(incoming_sids), Session.user_id == current_user.id))
        valid_sids = {row[0] for row in r.all()}

    db_events = []
    session_ids = set()
    for raw in batch.events:
        # Convert ms-since-epoch to NAIVE UTC datetime — column is `DateTime` (naive)
        ts = datetime.utcfromtimestamp(raw.timestamp / 1000)
        # Drop sessionId entirely if it doesn't reference a real session for this user
        sid = raw.sessionId if (raw.sessionId in valid_sids) else None
        url = raw.data.get("url") or raw.data.get("pageUrl") or ""
        domain = _domain(url)
        ev = Event(
            session_id=sid, user_id=current_user.id,
            event_type=raw.eventType, timestamp=ts,
            url=url[:500] if url else None, domain=domain,
            page_title=(raw.data.get("title") or raw.data.get("pageTitle") or "")[:300] or None,
            data=raw.data,
        )
        db_events.append(ev)
        if sid: session_ids.add(sid)
    db.add_all(db_events)
    away_answers = [ev for ev in db_events if ev.event_type == "AWAY_LABELED" and ev.session_id]
    # Update event counts
    for sid in session_ids:
        count = sum(1 for e in db_events if e.session_id == sid)
        r = await db.execute(select(Session).where(Session.id == sid))
        s = r.scalar_one_or_none()
        if s: s.total_events = (s.total_events or 0) + count
    await db.flush()
    # Your answer after time away labels the score Trackerr gave while you were away.
    # A break is neither focus nor distraction, so it is not used for training.
    answer_labels = {"On my phone": True, "Thinking or reading": False}
    labelled = False
    for ev in away_answers:
        distracted = answer_labels.get((ev.data or {}).get("label"))
        if distracted is None:
            continue
        r = await db.execute(select(FocusState).where(FocusState.session_id == ev.session_id,
                                                      FocusState.timestamp <= ev.timestamp)
                             .order_by(desc(FocusState.timestamp)).limit(1))
        fs = r.scalar_one_or_none()
        label = label_from_focus_state(fs, distracted, "away") if fs else None
        if label:
            db.add(label)
            labelled = True
    if labelled:
        await db.flush()
        bg.add_task(retrain, current_user.id)
    # Broadcast and trigger pipeline
    for raw in batch.events:
        if raw.sessionId:
            bg.add_task(ws_manager.broadcast_event, raw.sessionId, {"eventType": raw.eventType, "timestamp": raw.timestamp, "data": raw.data})
    for sid in session_ids:
        bg.add_task(_trigger_pipeline, sid, current_user.id)
    return {"ok": True, "processed": len(db_events)}

@router.get("/apps")
async def seen_apps(db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    """Apps the Mac helper has reported for you, newest first, so Preferences can offer them."""
    r = await db.execute(
        select(Event.data["app"].as_string(), Event.timestamp)
        .where(Event.user_id == current_user.id, Event.event_type == "DESKTOP_ACTIVITY")
        .order_by(desc(Event.timestamp)).limit(2000)
    )
    seen = []
    for app, _ in r.all():
        if app and app not in seen:
            seen.append(app)
    return seen[:30]


@router.get("")
@router.get("/")   # redirect_slashes=False is set globally; accept both forms
async def get_events(session_id: str | None = None, limit: int = 100, types: list[str] | None = Query(None), db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    """Newest first. types: only these event types, for example without the heartbeats."""
    q = select(Event)
    # INTERNAL service callers (e.g. context-builder) skip user_id filter so they can
    # read events for any session they're asked to analyze.
    if current_user.id != "internal":
        q = q.where(Event.user_id == current_user.id)
    if session_id:
        q = q.where(Event.session_id == session_id)
    if types:
        q = q.where(Event.event_type.in_(types))
    q = q.order_by(desc(Event.timestamp)).limit(limit)
    r = await db.execute(q)
    return [{"id": e.id, "sessionId": e.session_id, "eventType": e.event_type,
             "timestamp": e.timestamp.isoformat() if e.timestamp else None,
             "url": e.url, "domain": e.domain, "pageTitle": e.page_title, "data": e.data}
            for e in r.scalars().all()]

@router.get("/silences")
async def silences(session_id: str, min_s: int = Query(300, ge=1), db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    """Stretches of at least min_s seconds with no event at all, not even a heartbeat: the computer
    slept or Chrome was closed. Also the time of the last event. Only times, no page data."""
    q = select(Event.timestamp.label("t"), func.lag(Event.timestamp).over(order_by=Event.timestamp).label("before")).where(Event.session_id == session_id)
    if current_user.id != "internal":
        q = q.where(Event.user_id == current_user.id)
    times = q.subquery()
    r = await db.execute(select(times.c.before, times.c.t).where(times.c.t - times.c.before >= timedelta(seconds=min_s)).order_by(times.c.t))
    gaps = [{"start": to_ms(a), "end": to_ms(b)} for a, b in r.all()]
    last = (await db.execute(select(func.max(times.c.t)))).scalar()
    return {"silences": gaps, "last": to_ms(last)}


async def _trigger_pipeline(session_id: str, user_id: str):
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(f"{settings.CONTEXT_BUILDER_URL}/analyze", json={"session_id": session_id, "user_id": user_id, "latest_data": {}})
            if resp.status_code == 200:
                result = resp.json()
                await ws_manager.broadcast_focus(session_id, result)
                if result.get("isDistracted"): await ws_manager.broadcast_distraction(session_id, result)
    except Exception as e:
        logger.debug(f"Pipeline unavailable: {e}")

def _domain(url: str) -> str | None:
    try: return urlparse(url).netloc or None
    except: return None
