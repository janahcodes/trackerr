"""Adds up a day by activity from each session's activity lines."""
from datetime import datetime, timedelta, timezone

AWAY, OUTSIDE = "Away", "Outside Chrome"
UNNAMED = "Not named yet"
PAUSED = "Paused"   # a page left open with no typing, scrolling or clicking


def day_bounds(date: str, offset_min: int) -> tuple[int, int]:
    """Local midnight to midnight in UTC milliseconds. offset_min is JavaScript's
    getTimezoneOffset(): minutes to add to local time to get UTC (300 for New York in winter)."""
    local = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    start = local + timedelta(minutes=offset_min)
    return int(start.timestamp() * 1000), int((start + timedelta(days=1)).timestamp() * 1000)


def to_ms(dt: datetime | None) -> int | None:
    if dt is None:
        return None
    if dt.tzinfo is None:          # the database stores UTC without a zone
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def _name(line: dict) -> str:
    if line.get("away"):
        return AWAY
    if line.get("activity") == OUTSIDE:
        return OUTSIDE
    return UNNAMED if line.get("unsure") else line.get("activity", UNNAMED)


def summarize(sessions: list[dict], start_ms: int, end_ms: int) -> dict:
    """sessions: [{"id", "task", "timeline": [{"activity", "start", "end", "away", "unsure", "example"}]}].
    Returns minutes per activity for the day (lines clipped to the day), and per session."""
    totals, per_session = {}, []
    for s in sessions:
        mins = {}
        for line in s.get("timeline", []):
            # The side panel's paused minutes are the end of the line: count them as Paused.
            cut = line["end"] - int(line.get("pausedMinutes") or 0) * 60000
            for name, (a, b) in ((_name(line), (line["start"], cut)), (PAUSED, (cut, line["end"]))):
                a, b = max(a, start_ms), min(b, end_ms)
                if b <= a:
                    continue
                m = (b - a) / 60000
                mins[name] = mins.get(name, 0) + m
                t = totals.setdefault(name, {"minutes": 0.0, "examples": []})
                t["minutes"] += m
                ex = line.get("example") or ""
                if name != PAUSED and ex and ex not in t["examples"] and len(t["examples"]) < 3:
                    t["examples"].append(ex)
        if mins:
            per_session.append({"id": s["id"], "task": s.get("task", ""),
                                "minutes": {k: round(v, 1) for k, v in sorted(mins.items(), key=lambda kv: -kv[1])},
                                "total": round(sum(mins.values()), 1)})
    order = sorted(totals.items(), key=lambda kv: (kv[0] in (AWAY, UNNAMED, OUTSIDE, PAUSED), -kv[1]["minutes"]))
    activities = [{"activity": k, "minutes": round(v["minutes"], 1), "examples": v["examples"]} for k, v in order]
    working = sum(a["minutes"] for a in activities if a["activity"] not in (AWAY, PAUSED))
    return {"activities": activities, "sessions": per_session, "trackedMinutes": round(working, 1),
            "awayMinutes": round(totals.get(AWAY, {}).get("minutes", 0), 1),
            "pausedMinutes": round(totals.get(PAUSED, {}).get("minutes", 0), 1)}
