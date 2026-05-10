from sqlalchemy import Column, String, Integer, Float, Boolean, DateTime, Text, ForeignKey, JSON, Index
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base
import uuid

def gen_uuid(): return str(uuid.uuid4())

class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True, default=gen_uuid)
    email = Column(String, unique=True, nullable=False, index=True)
    username = Column(String, unique=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    created_at = Column(DateTime, server_default=func.now())
    sessions = relationship("Session", back_populates="user", cascade="all, delete-orphan")
    preferences = relationship("UserPreferences", back_populates="user", uselist=False, cascade="all, delete-orphan")
    calendar_events = relationship("CalendarEvent", back_populates="user", cascade="all, delete-orphan")

class UserPreferences(Base):
    __tablename__ = "user_preferences"
    id = Column(String, primary_key=True, default=gen_uuid)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    work_style = Column(String, default="deep_focus")
    primary_work_type = Column(String, default="knowledge_work")
    distraction_sensitivity = Column(String, default="medium")
    notification_level = Column(String, default="important")
    focus_session_target_minutes = Column(Integer, default=90)
    break_reminder_minutes = Column(Integer, default=25)
    allowed_sites = Column(JSON, default=list)
    blocked_sites = Column(JSON, default=list)
    work_hours_start = Column(Integer, default=9)
    work_hours_end = Column(Integer, default=18)
    timezone = Column(String, default="UTC")
    custom_context = Column(Text, default="")
    profile_data = Column(JSON, default=dict)
    calendar_feed_token = Column(String, nullable=True, index=True)
    onboarding_complete = Column(Boolean, default=False)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
    user = relationship("User", back_populates="preferences")

class Session(Base):
    __tablename__ = "sessions"
    id = Column(String, primary_key=True, default=gen_uuid)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    task = Column(String, nullable=False, default="")
    description = Column(Text, default="")
    started_at = Column(DateTime, server_default=func.now())
    ended_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True)
    total_events = Column(Integer, default=0)
    focus_score_avg = Column(Float, nullable=True)
    distraction_count = Column(Integer, default=0)
    user = relationship("User", back_populates="sessions")
    events = relationship("Event", back_populates="session", cascade="all, delete-orphan")
    focus_states = relationship("FocusState", back_populates="session", cascade="all, delete-orphan")

class Event(Base):
    __tablename__ = "events"
    id = Column(String, primary_key=True, default=gen_uuid)
    session_id = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    event_type = Column(String, nullable=False, index=True)
    timestamp = Column(DateTime, nullable=False, index=True)
    url = Column(String, nullable=True)
    domain = Column(String, nullable=True, index=True)
    page_title = Column(String, nullable=True)
    data = Column(JSON, default=dict)
    __table_args__ = (Index("idx_events_session_time", "session_id", "timestamp"),)
    session = relationship("Session", back_populates="events")

class FocusState(Base):
    __tablename__ = "focus_states"
    id = Column(String, primary_key=True, default=gen_uuid)
    session_id = Column(String, ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    timestamp = Column(DateTime, server_default=func.now(), index=True)
    final_score = Column(Float, nullable=False)
    is_distracted = Column(Boolean, default=False)
    focus_score = Column(Float, nullable=False)
    lightgbm_score = Column(Float, nullable=True)
    embedding_alignment = Column(Float, nullable=True)
    llm_intent_alignment = Column(Float, nullable=True)
    intent = Column(String, nullable=True)
    explanation = Column(String, nullable=True)
    llm_confidence = Column(Float, nullable=True)
    task_alignment = Column(Float, nullable=True)
    context_snapshot = Column(JSON, nullable=True)
    session = relationship("Session", back_populates="focus_states")

class CalendarEvent(Base):
    __tablename__ = "calendar_events"
    id = Column(String, primary_key=True, default=gen_uuid)
    user_id = Column(String, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title = Column(String, nullable=False)
    description = Column(Text, default="")
    start_date = Column(DateTime, nullable=False)
    end_date = Column(DateTime, nullable=True)
    event_type = Column(String, default="task")
    color = Column(String, default="#6366f1")
    all_day = Column(Boolean, default=False)
    completed = Column(Boolean, default=False)
    priority = Column(String, default="medium")
    reminder_minutes = Column(Integer, default=0, nullable=True)  # 0 = at event, >0 = N min before, null = none
    created_at = Column(DateTime, server_default=func.now())
    user = relationship("User", back_populates="calendar_events")

class TrainingLabel(Base):
    __tablename__ = "training_labels"
    id = Column(String, primary_key=True, default=gen_uuid)
    session_id = Column(String, nullable=True)
    user_id = Column(String, nullable=True)
    context_features = Column(JSON, nullable=False)
    label = Column(Float, nullable=False)
    label_source = Column(String, default="llm70b")
    created_at = Column(DateTime, server_default=func.now())
