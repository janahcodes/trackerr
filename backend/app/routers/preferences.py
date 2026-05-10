from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel
from typing import Optional, List
from app.database import get_db
from app.models import UserPreferences
from app.core.auth import get_current_user

router = APIRouter()

def _resolve_user_id(current_user, request: Request) -> str:
    """When called via the INTERNAL token (context-builder), allow the caller
    to specify the real user via X-User-Id. Otherwise use the authed user."""
    if getattr(current_user, "id", None) == "internal":
        x = request.headers.get("X-User-Id")
        if x: return x
    return current_user.id

class UpdateReq(BaseModel):
    workStyle: Optional[str] = None
    primaryWorkType: Optional[str] = None
    distractionSensitivity: Optional[str] = None
    notificationLevel: Optional[str] = None
    focusSessionTargetMinutes: Optional[int] = None
    breakReminderMinutes: Optional[int] = None
    allowedSites: Optional[List[str]] = None
    blockedSites: Optional[List[str]] = None
    workHoursStart: Optional[int] = None
    workHoursEnd: Optional[int] = None
    timezone: Optional[str] = None
    customContext: Optional[str] = None
    profileData: Optional[dict] = None
    onboardingComplete: Optional[bool] = None

def _ser(p: UserPreferences) -> dict:
    return {"workStyle": p.work_style, "primaryWorkType": p.primary_work_type,
            "distractionSensitivity": p.distraction_sensitivity, "notificationLevel": p.notification_level,
            "focusSessionTargetMinutes": p.focus_session_target_minutes, "breakReminderMinutes": p.break_reminder_minutes,
            "allowedSites": p.allowed_sites or [], "blockedSites": p.blocked_sites or [],
            "workHoursStart": p.work_hours_start, "workHoursEnd": p.work_hours_end,
            "timezone": p.timezone, "customContext": p.custom_context,
            "profileData": p.profile_data or {},
            "onboardingComplete": p.onboarding_complete}

@router.get("")
async def get_prefs(request: Request, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    uid = _resolve_user_id(current_user, request)
    r = await db.execute(select(UserPreferences).where(UserPreferences.user_id == uid))
    p = r.scalar_one_or_none()
    if not p:
        p = UserPreferences(user_id=uid)
        db.add(p); await db.flush()
    return _ser(p)

@router.patch("")
async def update_prefs(body: UpdateReq, request: Request, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    uid = _resolve_user_id(current_user, request)
    r = await db.execute(select(UserPreferences).where(UserPreferences.user_id == uid))
    p = r.scalar_one_or_none()
    if not p:
        p = UserPreferences(user_id=uid)
        db.add(p)
    if body.workStyle is not None: p.work_style = body.workStyle
    if body.primaryWorkType is not None: p.primary_work_type = body.primaryWorkType
    if body.distractionSensitivity is not None: p.distraction_sensitivity = body.distractionSensitivity
    if body.notificationLevel is not None: p.notification_level = body.notificationLevel
    if body.focusSessionTargetMinutes is not None: p.focus_session_target_minutes = body.focusSessionTargetMinutes
    if body.breakReminderMinutes is not None: p.break_reminder_minutes = body.breakReminderMinutes
    if body.allowedSites is not None: p.allowed_sites = body.allowedSites
    if body.blockedSites is not None: p.blocked_sites = body.blockedSites
    if body.workHoursStart is not None: p.work_hours_start = body.workHoursStart
    if body.workHoursEnd is not None: p.work_hours_end = body.workHoursEnd
    if body.timezone is not None: p.timezone = body.timezone
    if body.customContext is not None: p.custom_context = body.customContext
    if body.profileData is not None: p.profile_data = body.profileData
    if body.onboardingComplete is not None: p.onboarding_complete = body.onboardingComplete
    return _ser(p)
