"""What pulls you away, and this week against last week."""

AWAY_NAMES = {"away", "away from the computer"}


def distraction_kind(snapshot: dict | None) -> str:
    """The kind of distraction a score was about: the activity from the side panel when there is
    one (Shopping, Watching videos...), else the app outside Chrome, else the site."""
    s = snapshot or {}
    activity = str(s.get("activity") or "").strip()
    if activity.lower() in AWAY_NAMES:
        return "Away from the computer"
    if activity and activity != "Outside Chrome":
        return activity
    if s.get("app"):
        return f"{s['app']} (app)"
    return s.get("domain") or "Unknown"


def distraction_kinds(rows: list[tuple[dict | None, bool]], top: int = 8) -> dict:
    """rows: (snapshot, is_distracted) for each score. Share of distracted scores per kind."""
    counts = {}
    for snap, distracted in rows:
        if distracted:
            k = distraction_kind(snap)
            counts[k] = counts.get(k, 0) + 1
    total = sum(counts.values())
    kinds = sorted(counts.items(), key=lambda kv: -kv[1])
    out = [{"kind": k, "count": c, "share": round(c / total, 3)} for k, c in kinds[:top]]
    rest = sum(c for _, c in kinds[top:])
    if rest:
        out.append({"kind": "Other", "count": rest, "share": round(rest / total, 3)})
    return {"kinds": out, "distractedScores": total, "allScores": len(rows)}


def compare_weeks(this: dict, last: dict) -> dict:
    """this / last: {"sessions", "minutes", "avgFocus" (0-1 or None), "distractedShare" (0-1 or None)}."""
    def delta(k):
        a, b = this.get(k), last.get(k)
        return None if a is None or b is None else round(a - b, 3)
    return {"thisWeek": this, "lastWeek": last, "change": {k: delta(k) for k in ("sessions", "minutes", "avgFocus", "distractedShare")}}
