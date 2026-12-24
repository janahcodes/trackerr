"""How long was a session, really? The time from start to stop, minus the time the computer slept.

Chrome checks in every few seconds while the computer is awake. Five minutes with no event at all
means the lid was closed or Chrome was shut, so nobody was working in it. The side panel and the day
view call the same silence Away (SILENCE_S in context_builder/activity.py): keep the two equal."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.models import Event, Session

SILENCE = timedelta(minutes=5)
CLOCK_LIMIT = timedelta(hours=24)


def start_time(now: datetime, browser_ms: int | None) -> datetime:
    """Events carry the browser's clock, so a session starts by that clock too: Docker's can be
    minutes behind after sleep. A clock more than a day away from the server's is not believed."""
    if browser_ms is None:
        return now
    try:
        at = datetime.fromtimestamp(browser_ms / 1000, timezone.utc).replace(tzinfo=None)
    except (ValueError, OverflowError, OSError):
        return now
    return at if abs(at - now) <= CLOCK_LIMIT else now


def end_time(now: datetime, started: datetime | None, last_event: datetime | None, forgotten: bool = False) -> datetime:
    """Never before the newest event or the start, even when the server's clock is behind.
    forgotten: nobody pressed Stop. If it had already gone quiet, it ended at its last event."""
    if forgotten and last_event and now - last_event >= SILENCE:
        now = last_event
    return max(t for t in (now, started, last_event) if t)


def asleep_per_session(user_id: str, now: datetime, session_ids: list[str] | None = None):
    """Subquery (session_id, seconds): the silences of at least five minutes inside each session,
    including one that runs up to its end. A session without any events is left as it is."""
    next_event = func.lead(Event.timestamp).over(partition_by=Event.session_id, order_by=Event.timestamp)
    which = Event.session_id.isnot(None) if session_ids is None else Event.session_id.in_(session_ids)
    steps = (select(Event.session_id, Event.timestamp.label("quiet"), next_event.label("back"))
             .where(Event.user_id == user_id, which).subquery())
    end = func.coalesce(Session.ended_at, now)
    a = func.greatest(steps.c.quiet, Session.started_at)
    b = func.least(func.coalesce(steps.c.back, end), end)
    return (select(Session.id.label("session_id"), func.sum(func.extract("epoch", b - a)).label("seconds"))
            .join(steps, steps.c.session_id == Session.id)
            .where(b - a >= SILENCE).group_by(Session.id).subquery())


def awake_seconds(asleep):
    """Seconds of a finished session without the time asleep. Outer join `asleep` to use it."""
    return func.greatest(func.extract("epoch", Session.ended_at - Session.started_at) - func.coalesce(asleep.c.seconds, 0), 0)
