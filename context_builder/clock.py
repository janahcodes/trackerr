"""What time is it? Events are stamped by Chrome on your computer, but this service runs in Docker,
whose clock can fall minutes behind after the computer sleeps. Then "now" would be before events
that already happened: lines with negative minutes, and fresh activity that looks missing.
Nothing can happen later than now, so now is at least the time of the newest event."""
from datetime import datetime
from typing import Iterable


def not_before(now: datetime, event_times: Iterable[datetime | None]) -> datetime:
    return max([now, *(t for t in event_times if t)])
