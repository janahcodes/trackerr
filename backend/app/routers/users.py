import logging
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import delete, select
from pydantic import BaseModel, EmailStr
from app.core.config import settings
from app.database import get_db
from app.models import CalendarEvent, Event, FocusState, Session, TrainingLabel, User, UserPreferences
from app.core.account import LoginGuard, password_problem
from app.core.auth import hash_password, verify_password, create_access_token, get_current_user

logger = logging.getLogger(__name__)
guard = LoginGuard()

router = APIRouter()

class RegisterRequest(BaseModel):
    email: EmailStr
    username: str
    password: str

class LoginRequest(BaseModel):
    email: EmailStr
    password: str

@router.post("/register")
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)):
    r = await db.execute(select(User).where(User.email == body.email))
    if r.scalar_one_or_none():
        raise HTTPException(400, "Email already registered")
    r2 = await db.execute(select(User).where(User.username == body.username))
    if r2.scalar_one_or_none():
        raise HTTPException(400, "Username already taken")
    problem = password_problem(body.password, body.email, body.username)
    if problem:
        raise HTTPException(400, problem)
    user = User(email=body.email, username=body.username, hashed_password=hash_password(body.password))
    db.add(user)
    await db.flush()
    db.add(UserPreferences(user_id=user.id))
    token = create_access_token({"sub": user.id, "username": user.username})
    return {"token": token, "userId": user.id, "username": user.username, "email": user.email}

@router.post("/login")
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    key = body.email.lower()
    wait = guard.blocked_for(key)
    if wait:
        raise HTTPException(429, f"Too many wrong passwords. Try again in {wait // 60 + 1} minutes.",
                            headers={"Retry-After": str(wait)})
    r = await db.execute(select(User).where(User.email == body.email))
    user = r.scalar_one_or_none()
    if not user or not verify_password(body.password, user.hashed_password):
        guard.failed(key)
        raise HTTPException(401, "Invalid credentials")
    guard.succeeded(key)
    token = create_access_token({"sub": user.id, "username": user.username})
    return {"token": token, "userId": user.id, "username": user.username, "email": user.email}

@router.get("/me")
async def me(current_user=Depends(get_current_user)):
    return {"id": current_user.id, "email": current_user.email, "username": current_user.username}


def _row(obj, skip=("hashed_password",)):
    out = {}
    for c in obj.__table__.columns:
        if c.name in skip:
            continue
        v = getattr(obj, c.name)
        out[c.name] = v.isoformat() if hasattr(v, "isoformat") else v
    return out


@router.get("/me/export")
async def export_my_data(db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    """Everything Trackerr keeps about you, as one JSON file."""
    uid = current_user.id
    async def rows(model):
        return [_row(x) for x in (await db.execute(select(model).where(model.user_id == uid))).scalars().all()]
    data = {
        "exportedAt": datetime.now(timezone.utc).isoformat(),
        "account": _row(current_user),
        "preferences": await rows(UserPreferences),
        "sessions": await rows(Session),
        "events": await rows(Event),
        "focusScores": await rows(FocusState),
        "calendar": await rows(CalendarEvent),
        "labels": await rows(TrainingLabel),
    }
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            data["personalModel"] = (await client.get(f"{settings.LGBM_URL}/status/{uid}")).json()
    except Exception:
        data["personalModel"] = None
    name = f"trackerr-export-{datetime.now().strftime('%Y-%m-%d')}.json"
    return JSONResponse(data, headers={"Content-Disposition": f'attachment; filename="{name}"'})


class DeleteRequest(BaseModel):
    password: str


@router.post("/me/delete")
async def delete_my_account(body: DeleteRequest, db: AsyncSession = Depends(get_db), current_user=Depends(get_current_user)):
    """Delete the account and everything recorded for it, including the personal model.
    Asks for the password again so a stolen, still-open dashboard cannot do it."""
    if not getattr(current_user, "hashed_password", None) or not verify_password(body.password, current_user.hashed_password):
        raise HTTPException(403, "Wrong password")
    uid = current_user.id
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            (await client.delete(f"{settings.LGBM_URL}/user/{uid}")).raise_for_status()
    except Exception as e:
        logger.warning("Could not delete the personal model: %s", type(e).__name__)
        raise HTTPException(503, "Could not delete your personal model right now, so nothing was deleted. Try again.")
    for model in (TrainingLabel, FocusState, Event, CalendarEvent, Session, UserPreferences):
        await db.execute(delete(model).where(model.user_id == uid))
    await db.execute(delete(User).where(User.id == uid))
    await db.commit()
    return {"deleted": True}
