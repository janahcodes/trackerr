from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import logging

from sqlalchemy import select

from app.database import engine, Base, AsyncSessionLocal
from app.models import Session
from app.routers import events, sessions, users, analytics, calendar, preferences, training, activity
from app.core.websocket_manager import ws_manager
from app.core.auth import verify_token

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Idempotent additive migrations (Postgres supports IF NOT EXISTS)
        await conn.exec_driver_sql(
            "ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS profile_data JSONB DEFAULT '{}'::jsonb"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE calendar_events ADD COLUMN IF NOT EXISTS reminder_minutes INTEGER DEFAULT 0"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS calendar_feed_token VARCHAR"
        )
    logger.info("✅ Database tables created")
    yield
    await engine.dispose()

app = FastAPI(
    title="Trackerr API",
    version="1.0.0",
    lifespan=lifespan,
    redirect_slashes=False
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_origin_regex=r"chrome-extension://.*",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(users.router,       prefix="/api/users",       tags=["users"])
app.include_router(sessions.router,    prefix="/api/sessions",    tags=["sessions"])
app.include_router(events.router,      prefix="/api/events",      tags=["events"])
app.include_router(analytics.router,   prefix="/api/analytics",   tags=["analytics"])
app.include_router(calendar.router,    prefix="/api/calendar",    tags=["calendar"])
app.include_router(preferences.router, prefix="/api/preferences", tags=["preferences"])
app.include_router(training.router,    prefix="/api/training",    tags=["training"])
app.include_router(activity.router,    prefix="/api/activity",    tags=["activity"])

@app.websocket("/ws/session/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str, token: str | None = None):
    # Only the session's owner may watch it live.
    try:
        user_id = verify_token(token or "").get("sub")
        async with AsyncSessionLocal() as db:
            owned = await db.scalar(
                select(Session.id).where(Session.id == session_id, Session.user_id == user_id)
            )
    except HTTPException:
        owned = None
    if not owned:
        await websocket.close(code=1008)
        return
    await ws_manager.connect(websocket, session_id)
    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket, session_id)

@app.get("/health")
async def health():
    return {"status": "ok", "version": "1.0.0"}
