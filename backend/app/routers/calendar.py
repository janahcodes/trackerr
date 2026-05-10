from fastapi import APIRouter, Depends, HTTPException, Response, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_
from pydantic import BaseModel
from datetime import datetime, timezone
from typing import Optional
import secrets
from app.database import get_db
from app.models import CalendarEvent, UserPreferences
from app.core.auth import get_current_user

router = APIRouter()

class CreateReq(BaseModel):
    title: str
    description: str = ""
    startDate: str
    endDate: Optional[str] = None
    eventType: str = "task"
    color: str = "#6366f1"
    allDay: bool = False
    priority: str = "medium"
    reminderMinutes: Optional[int] = 0

class UpdateReq(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    startDate: Optional[str] = None
    endDate: Optional[str] = None
    completed: Optional[bool] = None
    color: Optional[str] = None
    priority: Optional[str] = None
    reminderMinutes: Optional[int] = None

def _parse(s: Optional[str]) -> Optional[datetime]:
    if not s: return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        # Column is `DateTime` (naive). Convert to UTC then strip tzinfo so asyncpg accepts it.
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except Exception:
        return None

def _utc_iso(dt):
    if dt is None: return None
    if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")

def _ser(e: CalendarEvent) -> dict:
    return {"id": e.id, "title": e.title, "description": e.description,
            "startDate": _utc_iso(e.start_date),
            "endDate": _utc_iso(e.end_date),
            "eventType": e.event_type, "color": e.color, "allDay": e.all_day,
            "completed": e.completed, "priority": e.priority,
            "reminderMinutes": e.reminder_minutes if e.reminder_minutes is not None else 0}

@router.get("")
async def get_events(year: Optional[int] = None, month: Optional[int] = None, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    q = select(CalendarEvent).where(CalendarEvent.user_id == current_user.id)
    if year and month:
        # Naive UTC bounds — column is `DateTime` (naive). Postgres rejects naive-vs-aware comparison.
        start = datetime(year, month, 1)
        end = datetime(year + (1 if month == 12 else 0), (month % 12) + 1, 1)
        q = q.where(and_(CalendarEvent.start_date >= start, CalendarEvent.start_date < end))
    q = q.order_by(CalendarEvent.start_date)
    r = await db.execute(q)
    return [_ser(e) for e in r.scalars().all()]

@router.post("")
async def create_event(body: CreateReq, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    start = _parse(body.startDate)
    if not start: raise HTTPException(400, "Invalid or missing startDate")
    ev = CalendarEvent(user_id=current_user.id, title=body.title, description=body.description,
                       start_date=start, end_date=_parse(body.endDate), event_type=body.eventType,
                       color=body.color, all_day=body.allDay, priority=body.priority,
                       reminder_minutes=body.reminderMinutes if body.reminderMinutes is not None else 0)
    db.add(ev)
    await db.flush()
    return _ser(ev)


# ── Calendar subscription (webcal) ──────────────────────────────────────────
# IMPORTANT: these specific-path routes MUST be defined BEFORE the catch-all
# /{event_id} routes below. FastAPI matches routes in registration order, so
# DELETE /subscribe would otherwise be consumed by DELETE /{event_id}.

async def _get_or_create_prefs(db: AsyncSession, user_id: str) -> UserPreferences:
    r = await db.execute(select(UserPreferences).where(UserPreferences.user_id == user_id))
    p = r.scalar_one_or_none()
    if not p:
        p = UserPreferences(user_id=user_id)
        db.add(p); await db.flush()
    return p

@router.get("/subscription")
async def get_subscription(db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    p = await _get_or_create_prefs(db, current_user.id)
    return {"subscribed": bool(p.calendar_feed_token), "token": p.calendar_feed_token}

@router.post("/subscribe")
async def subscribe(db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    p = await _get_or_create_prefs(db, current_user.id)
    if not p.calendar_feed_token:
        p.calendar_feed_token = secrets.token_urlsafe(24)
    return {"subscribed": True, "token": p.calendar_feed_token}

@router.delete("/subscribe")
async def unsubscribe(db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    p = await _get_or_create_prefs(db, current_user.id)
    p.calendar_feed_token = None
    return {"subscribed": False}


def _ics_dt(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

def _ics_esc(s: str) -> str:
    if not s: return ""
    return s.replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")

@router.get("/feed.ics")
async def calendar_feed(token: str = Query(...), db: AsyncSession = Depends(get_db)):
    """Public, unauthenticated .ics feed — secured by an opaque per-user token in the URL.
    Designed for `webcal://` subscriptions in macOS Calendar / Google Calendar / Outlook."""
    r = await db.execute(select(UserPreferences).where(UserPreferences.calendar_feed_token == token))
    p = r.scalar_one_or_none()
    if not p:
        raise HTTPException(404, "Invalid or revoked subscription token")
    re = await db.execute(select(CalendarEvent).where(CalendarEvent.user_id == p.user_id).order_by(CalendarEvent.start_date))
    events = re.scalars().all()
    now = datetime.utcnow()
    from datetime import timedelta as _td
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Trackerr//Calendar//EN", "CALSCALE:GREGORIAN",
             "X-WR-CALNAME:Trackerr", "X-PUBLISHED-TTL:PT15M"]
    for e in events:
        if not e.start_date: continue
        end = e.end_date if e.end_date else (e.start_date + _td(hours=1))
        lines += [
            "BEGIN:VEVENT",
            f"UID:{e.id}@trackerr",
            f"DTSTAMP:{_ics_dt(now)}",
            f"DTSTART:{_ics_dt(e.start_date)}",
            f"DTEND:{_ics_dt(end)}",
            f"SUMMARY:{_ics_esc(e.title or '')}",
        ]
        if e.description:
            lines.append(f"DESCRIPTION:{_ics_esc(e.description)}")
        rm = e.reminder_minutes
        if rm is not None and rm > 0:
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_ics_esc(e.title or '')}",
                      f"TRIGGER:-PT{int(rm)}M", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    body = "\r\n".join(lines) + "\r\n"
    return Response(content=body, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": "inline; filename=trackerr.ics"})


# ── Per-event CRUD ──────────────────────────────────────────────────────────
# These catch-all /{event_id} routes must come AFTER all specific paths above.

@router.patch("/{event_id}")
async def update_event(event_id: str, body: UpdateReq, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    r = await db.execute(select(CalendarEvent).where(CalendarEvent.id == event_id, CalendarEvent.user_id == current_user.id))
    ev = r.scalar_one_or_none()
    if not ev: raise HTTPException(404, "Not found")
    if body.title is not None: ev.title = body.title
    if body.description is not None: ev.description = body.description
    if body.startDate is not None:
        p = _parse(body.startDate)
        if p: ev.start_date = p
    if body.endDate is not None: ev.end_date = _parse(body.endDate)
    if body.completed is not None: ev.completed = body.completed
    if body.color is not None: ev.color = body.color
    if body.priority is not None: ev.priority = body.priority
    if body.reminderMinutes is not None: ev.reminder_minutes = body.reminderMinutes
    return _ser(ev)

@router.delete("/{event_id}")
async def delete_event(event_id: str, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    r = await db.execute(select(CalendarEvent).where(CalendarEvent.id == event_id, CalendarEvent.user_id == current_user.id))
    ev = r.scalar_one_or_none()
    if not ev: raise HTTPException(404, "Not found")
    await db.delete(ev)
    return {"ok": True}
