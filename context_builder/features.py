"""
Context Feature Builder
Converts raw event logs into structured behavioral state vectors.

Features computed:
- Time-based: time on page, dwell time, session duration, hour of day
- Navigation: tab switches per minute, URL changes, site diversity
- Typing: WPM, keystroke rate, typing vs reading ratio
- Engagement: scroll depth, click rate, media time
- Temporal decay: recent activity weighting
- Task continuity: domain consistency, semantic drift
- Idle patterns: gap durations, cursor stillness
"""
import math
from datetime import datetime, timezone, timedelta
from collections import Counter
from urllib.parse import urlparse
from typing import Any

import task_match




# Apps outside the browser, as the Mac helper names them. Lower case.
# Which apps are work or distraction is each person's choice in Preferences.
BROWSER_APPS = {"google chrome", "chrome", "safari", "arc", "firefox", "brave browser", "microsoft edge"}
# The Mac shows this when the screen is locked.
LOCKED_APPS = {"loginwindow", "screensaverengine"}
AWAY_AFTER_S = 180
DESKTOP_MAX_S = 3600  # a report stays current until you return to Chrome, at most an hour



class ContextFeatureBuilder:
    """
    Stateful feature builder that maintains a rolling window of events per session.
    """

    def __init__(self, window_seconds: int = 120):
        self.window_seconds = window_seconds  # 2 minute behavioral window

    def build(self, events: list[dict], task: str = "", task_description: str = "", preferences: dict = None, now: datetime | None = None) -> dict:
        """
        Main entry point. Returns structured behavioral context.

        Args:
            events: List of raw events sorted by timestamp (recent last)
            task: Current task description
            task_description: Detailed task context
            preferences: User preferences

        Returns:
            context: {
                features: dict of numeric ML features,
                text: str for embeddings / LLM,
                metadata: additional context
            }
        """
        if not events:
            return self._empty_context(task)

        now = now or datetime.now(timezone.utc)
        # The API returns newest first; everything below expects the newest event last.
        ordered = sorted((e for e in events if self._get_ts(e)), key=self._get_ts)
        # Behaviour features use the last 2 minutes of real activity. Background pings
        # (Chrome checking in while it is not in front) are not activity.
        recent = [e for e in self._filter_recent(ordered, now) if self._is_activity(e)]

        # ── Feature groups ──────────────────────────────────────────────────
        time_features = self._time_features(recent, now)
        nav_features = self._navigation_features(recent)
        typing_features = self._typing_features(recent)
        engagement_features = self._engagement_features(recent)
        idle_features = self._idle_features(recent, now)
        domain_features = self._domain_features(recent)
        decay_features = self._temporal_decay_features(recent, now)
        task_cont = self._task_continuity(recent, task)
        task_pages = self.task_match_features(recent, task)
        windows = self.window_features([e for e in ordered if self._is_activity(e)], now)
        desktop = self.desktop_features(ordered, now, preferences or {})
        state = self.state_features(ordered, now)

        # Combine all numeric features
        features = {
            **time_features,
            **nav_features,
            **typing_features,
            **engagement_features,
            **idle_features,
            **domain_features,
            **decay_features,
            **task_cont,
            **task_pages,
            **desktop,
            **state,
            **windows,
        }
        # Idle comes from the system's own idle signal, however long ago it changed.
        features["is_idle"] = int(state["system_idle_s"] > 0)

        # Apply user preference adjustments
        if preferences:
            features = self._apply_preferences(features, preferences)

        # Build text description for LLM + embeddings
        text = self._build_text_context(recent, task, task_description, features)

        # Build metadata
        metadata = {
            "eventCount": len(recent),
            "uniqueDomains": domain_features["unique_domains"],
            "currentDomain": self._get_current_domain(recent),
            "currentTitle": self._get_current_title(recent),
            "sessionTask": task,
            "desktopApp": self._desktop_report(ordered, now).get("app", ""),
        }

        return {
            "features": features,
            "text": text,
            "metadata": metadata,
            "timestamp": now.isoformat(),
        }

    # ── FEATURE GROUPS ──────────────────────────────────────────────────────

    WINDOWS = {"1m": 60, "5m": 300, "15m": 900, "60m": 3600}
    BIN_S = 30   # a 30-second slice with any action counts as active

    def window_features(self, events: list[dict], now: datetime) -> dict:
        """The same behaviour measured over the last 1, 5, 15 and 60 minutes, plus how the last
        minute differs from the last 15. One window alone cannot tell a short check of the phone
        from a slow drift away from the task; the personal model can learn from all of them.
        Rates are divided by the time actually covered, so the first minutes of a session are not diluted."""
        out = {}
        times = [(self._get_ts(e), e) for e in events]
        first = min((t for t, _ in times), default=now)
        for name, secs in self.WINDOWS.items():
            start = now - timedelta(seconds=secs)
            span_s = max(self.BIN_S, min(secs, (now - first).total_seconds()))
            mins = span_s / 60
            inside = [e for t, e in times if t >= start]
            kinds = [e["event_type"] for e in inside]
            domains = [self._extract_domain(self._effective_url(e)) for e in inside if self._effective_url(e)]
            keys = sum((e.get("data") or {}).get("keystrokeCount", 0) for e in inside if e["event_type"] == "TYPING_STOPPED")
            bins = {int((now - t).total_seconds() // self.BIN_S) for t, _ in times if t >= start}
            out.update({
                f"events_per_min_{name}": len(inside) / mins,
                f"tab_switches_per_min_{name}": sum(k in ("TAB_SWITCHED", "TAB_CREATED") for k in kinds) / mins,
                f"url_changes_per_min_{name}": kinds.count("URL_CHANGED") / mins,
                f"keystrokes_per_min_{name}": keys / mins,
                f"clicks_per_min_{name}": kinds.count("CLICK") / mins,
                f"active_share_{name}": min(1.0, len(bins) / max(1, round(span_s / self.BIN_S))),
                f"unique_domains_{name}": len(set(domains)),
                f"domain_switches_{name}": sum(1 for a, b in zip(domains, domains[1:]) if a != b),
            })
        for k in ("tab_switches_per_min", "keystrokes_per_min", "active_share", "events_per_min"):
            out[f"{k}_change"] = out[f"{k}_1m"] - out[f"{k}_15m"]
        return out

    def _time_features(self, events: list[dict], now: datetime) -> dict:
        if not events:
            return {"hour_of_day": now.hour, "day_of_week": now.weekday(), "time_since_first_event_s": 0}
        first_ts = self._get_ts(events[0])
        last_ts = self._get_ts(events[-1])
        return {
            "hour_of_day": now.hour,
            "day_of_week": now.weekday(),
            "time_since_first_event_s": (now - first_ts).total_seconds() if first_ts else 0,
            "time_since_last_event_s": (now - last_ts).total_seconds() if last_ts else 999,
            "window_event_density": len(events) / max(1, (now - first_ts).total_seconds()) * 60 if first_ts else 0,
        }

    def _navigation_features(self, events: list[dict]) -> dict:
        tab_switches = sum(1 for e in events if e["event_type"] in ("TAB_SWITCHED", "TAB_CREATED"))
        url_changes = sum(1 for e in events if e["event_type"] == "URL_CHANGED")
        nav_events = sum(1 for e in events if e["event_type"] in ("URL_CHANGED", "TAB_SWITCHED", "NAVIGATION_COMPLETED"))
        window_minutes = self.window_seconds / 60

        return {
            "tab_switches_per_min": tab_switches / window_minutes,
            "url_changes_per_min": url_changes / window_minutes,
            "nav_events_per_min": nav_events / window_minutes,
            "tab_switches_total": tab_switches,
            "url_changes_total": url_changes,
        }

    def _typing_features(self, events: list[dict]) -> dict:
        typing_events = [e for e in events if e["event_type"] == "TYPING_STOPPED"]
        if not typing_events:
            return {"typing_wpm_avg": 0, "typing_duration_s": 0, "typing_rate": 0, "keystroke_count": 0}

        wpms = [e["data"].get("wpm", 0) for e in typing_events if e.get("data")]
        durations = [e["data"].get("durationMs", 0) / 1000 for e in typing_events if e.get("data")]
        keystrokes = [e["data"].get("keystrokeCount", 0) for e in typing_events if e.get("data")]

        return {
            "typing_wpm_avg": sum(wpms) / len(wpms) if wpms else 0,
            "typing_duration_s": sum(durations),
            "typing_rate": sum(durations) / self.window_seconds,
            "keystroke_count": sum(keystrokes),
            "typing_sessions": len(typing_events),
        }

    def _engagement_features(self, events: list[dict]) -> dict:
        clicks = sum(1 for e in events if e["event_type"] == "CLICK")
        scrolls = [e for e in events if e["event_type"] == "SCROLL_EVENT"]
        scroll_depth = max((e["data"].get("scrollPercent", 0) for e in scrolls if e.get("data")), default=0)
        media_playing = sum(1 for e in events if e["event_type"] == "MEDIA_PLAY")
        copies = sum(1 for e in events if e["event_type"] == "TEXT_COPIED")
        selections = sum(1 for e in events if e["event_type"] == "TEXT_SELECTED")
        form_submits = sum(1 for e in events if e["event_type"] == "FORM_SUBMITTED")
        searches = sum(1 for e in events if e["event_type"] == "SEARCH_PERFORMED")

        window_minutes = self.window_seconds / 60
        return {
            "clicks_per_min": clicks / window_minutes,
            "scroll_depth_max": scroll_depth,
            "media_playing": media_playing,
            "text_selections": selections,
            "text_copies": copies,
            "form_submissions": form_submits,
            "searches_per_min": searches / window_minutes,
            "engagement_score": min(1.0, (clicks * 0.1 + selections * 0.3 + copies * 0.5 + form_submits * 1.0) / 5),
        }

    def _idle_features(self, events: list[dict], now: datetime) -> dict:
        idle_changes = [e for e in events if e["event_type"] == "IDLE_STATE_CHANGED"]
        extended_idle = sum(1 for e in events if e["event_type"] == "EXTENDED_INACTIVITY")
        window_blur = sum(1 for e in events if e["event_type"] == "WINDOW_BLURRED")
        
        is_currently_idle = False
        if idle_changes:
            last_idle = idle_changes[-1]
            is_currently_idle = last_idle["data"].get("state") in ("idle", "locked")

        # Compute gap between events
        gaps = []
        sorted_events = sorted(events, key=lambda e: self._get_ts(e) or now)
        for i in range(1, len(sorted_events)):
            t1 = self._get_ts(sorted_events[i - 1])
            t2 = self._get_ts(sorted_events[i])
            if t1 and t2:
                gap = (t2 - t1).total_seconds()
                if gap > 0:
                    gaps.append(gap)

        return {
            "is_idle": int(is_currently_idle),
            "idle_state_changes": len(idle_changes),
            "extended_idle_count": extended_idle,
            "window_blur_count": window_blur,
            "avg_event_gap_s": sum(gaps) / len(gaps) if gaps else 0,
            "max_event_gap_s": max(gaps) if gaps else 0,
        }

    @staticmethod
    def _is_activity(event: dict) -> bool:
        kind = event["event_type"]
        if kind == "EXTENDED_INACTIVITY":
            return False
        if kind == "HEARTBEAT":
            return bool(event.get("data", {}).get("windowFocused"))
        return True

    def state_features(self, events: list[dict], now: datetime) -> dict:
        """Is Chrome in front, and is the computer idle? Read from all fetched events (about 15 minutes),
        because these change rarely and the last change can be older than the 2-minute window."""
        focused, since = True, None
        for e in events:
            kind, data = e["event_type"], e.get("data", {})
            if kind == "WINDOW_FOCUSED" or (kind == "HEARTBEAT" and data.get("windowFocused")):
                state = True
            elif kind == "WINDOW_BLURRED" or (kind == "HEARTBEAT" and data.get("windowFocused") is False):
                state = False
            else:
                continue
            if state != focused or since is None:
                focused, since = state, self._get_ts(e)
        outside = 0.0 if focused or not since else (now - since).total_seconds()

        idle_s, locked = 0.0, 0
        changes = [e for e in events if e["event_type"] == "IDLE_STATE_CHANGED"]
        if changes:
            last = changes[-1]
            state = last.get("data", {}).get("state")
            if state in ("idle", "locked"):
                # Chrome says "idle" after 60 seconds without input, so add those 60 seconds.
                idle_s = (now - self._get_ts(last)).total_seconds() + (60 if state == "idle" else 0)
                locked = int(state == "locked")
        return {"chrome_focused": int(focused), "outside_chrome_s": outside,
                "system_idle_s": idle_s, "system_locked": locked}

    def _desktop_report(self, events: list[dict], now: datetime) -> dict:
        """The helper's latest report, if you have not come back to Chrome since. The helper only
        sends when something changes, so a report stays true until Chrome is in front again."""
        last = None
        for e in events:
            kind, data = e["event_type"], e.get("data", {})
            if kind == "DESKTOP_ACTIVITY":
                last = e
            elif kind == "WINDOW_FOCUSED" or (kind == "HEARTBEAT" and data.get("windowFocused")):
                last = None
        if not last:
            return {}
        age = (now - self._get_ts(last)).total_seconds()
        if age > DESKTOP_MAX_S:
            return {}
        data = dict(last.get("data", {}))
        if data.get("away"):
            data["idleSeconds"] = float(data.get("idleSeconds") or 0) + age  # still away
        return data

    @staticmethod
    def _app_list(prefs: dict, key: str) -> set[str]:
        items = (prefs.get("profileData") or {}).get(key) or []
        return {str(a).strip().lower() for a in items if str(a).strip()}

    def desktop_features(self, events: list[dict], now: datetime, prefs: dict | None = None) -> dict:
        """What the Mac helper saw. All zero when it is not running, so Chrome-only use is unchanged."""
        report = self._desktop_report(events, now)
        app = str(report.get("app") or "").strip().lower()
        if not app:
            return {"desktop_active": 0, "desktop_in_browser": 0, "desktop_work_app": 0,
                    "desktop_distraction_app": 0, "desktop_away": 0, "desktop_locked": 0,
                    "desktop_idle_s": 0, "desktop_app_name": ""}
        prefs = prefs or {}
        idle = float(report.get("idleSeconds") or 0)
        work = app in self._app_list(prefs, "workApps")
        distraction = app in self._app_list(prefs, "distractionApps")
        return {
            "desktop_active": 1,
            "desktop_in_browser": int(app in BROWSER_APPS),
            "desktop_work_app": int(work),
            "desktop_distraction_app": int(distraction),
            "desktop_away": int(idle >= AWAY_AFTER_S or app in LOCKED_APPS),
            "desktop_locked": int(app in LOCKED_APPS),
            "desktop_idle_s": idle,
            "desktop_app_name": str(report.get("app") or ""),
        }

    def _domain_features(self, events: list[dict]) -> dict:
        domains = []
        for e in events:
            url = self._effective_url(e)
            if not url:
                continue
            domain = e.get("domain") or self._extract_domain(url)
            if domain:
                domains.append(domain)

        if not domains:
            return {"unique_domains": 0, "domain_switches": 0}

        domain_counts = Counter(domains)
        total = len(domains)

        switches = sum(1 for i in range(1, len(domains)) if domains[i] != domains[i - 1])

        return {
            "unique_domains": len(domain_counts),
            "domain_switches": switches,
            "top_domain": domain_counts.most_common(1)[0][0] if domain_counts else "",
        }

    def task_match_features(self, events: list[dict], task: str) -> dict:
        """How many recent pages match the task, judged by the text model (task_match.py), not by site lists.
        A YouTube lecture can be on task and a GitHub repo off task."""
        pages = []
        for e in reversed(events):
            url = self._effective_url(e)
            title = e.get("page_title") or (e.get("data") or {}).get("title") or (e.get("data") or {}).get("pageTitle") or ""
            if url and title:
                text = f"{title} · {self._extract_domain(url)}"
                if text not in pages:
                    pages.append(text)
            if len(pages) == 10:
                break
        if not task or not task.strip() or not pages:
            return {"on_task_page_ratio": 0.0, "off_task_page_ratio": 0.0, "task_match_mean": 0.5}
        sims = task_match.similarities([task] * len(pages), pages)
        on = sum(s >= task_match.CUT for s in sims)
        return {"on_task_page_ratio": on / len(sims), "off_task_page_ratio": 1 - on / len(sims),
                "task_match_mean": sum(sims) / len(sims)}

    def _temporal_decay_features(self, events: list[dict], now: datetime) -> dict:
        """Time-decay weighted activity score — recent events matter more."""
        if not events:
            return {"decayed_activity_score": 0}

        decay_lambda = 0.02  # decay rate per second
        score = 0.0
        for e in events:
            ts = self._get_ts(e)
            if ts:
                age = (now - ts).total_seconds()
                weight = math.exp(-decay_lambda * age)
                score += weight

        return {"decayed_activity_score": min(1.0, score / 20)}

    def _task_continuity(self, events: list[dict], task: str) -> dict:
        """
        How well do recent page titles and search queries match the stated task?

        Search queries are treated as high-signal intent markers — if the user
        searched for something unrelated to the task it's a strong distraction
        indicator even if the domain looks neutral (e.g. Google, ChatGPT).
        """
        _STOPWORDS = {"a", "an", "the", "and", "or", "of", "to", "in", "for",
                      "on", "with", "my", "i", "is", "are", "be", "do", "its"}

        titles = [e.get("page_title", "") or e.get("data", {}).get("pageTitle", "")
                  for e in events[-20:]]
        titles = [t for t in titles if t]

        # Search queries reveal what the user actually intended to look up — strong signal
        searches = [
            e["data"].get("query", "")
            for e in events[-20:]
            if e.get("event_type") == "SEARCH_PERFORMED"
            and e.get("data") and e["data"].get("query")
        ]

        if not task:
            return {"task_continuity_score": 0.5, "titles_matching_task": 0, "off_task_searches": 0}

        task_words = set(task.lower().split()) - _STOPWORDS
        if not task_words:
            return {"task_continuity_score": 0.5, "titles_matching_task": 0, "off_task_searches": 0}

        def _matches(text: str) -> bool:
            words = set(text.lower().replace("-", " ").replace(".", " ").split())
            return bool(task_words & words)

        # Title score
        title_matches = sum(1 for t in titles if _matches(t))
        title_score = (title_matches / len(titles)) if titles else None  # None = no data

        # Search score (each search directly shows intent)
        on_task_searches  = sum(1 for s in searches if _matches(s))
        off_task_searches = len(searches) - on_task_searches
        search_score = (on_task_searches / len(searches)) if searches else None

        # Combine: if both signals exist weight equally; otherwise use whichever exists
        if title_score is not None and search_score is not None:
            combined = title_score * 0.5 + search_score * 0.5
        elif search_score is not None:
            combined = search_score  # searches alone are reliable enough
        elif title_score is not None:
            combined = title_score
        else:
            combined = 0.5  # no signal

        return {
            "task_continuity_score": max(0.0, min(1.0, combined)),
            "titles_matching_task": title_matches,
            "off_task_searches": off_task_searches,
        }

    def _apply_preferences(self, features: dict, prefs: dict) -> dict:
        """Adjust thresholds based on user preferences."""
        sensitivity = prefs.get("distractionSensitivity", "medium")
        multiplier = {"low": 0.7, "medium": 1.0, "high": 1.4}.get(sensitivity, 1.0)
        features["distraction_sensitivity_multiplier"] = multiplier
        return features

    # ── TEXT CONTEXT ────────────────────────────────────────────────────────
    def _build_text_context(self, events: list[dict], task: str, description: str, features: dict) -> str:
        """Build rich text for LLM/embedding input."""
        current_domain = self._get_current_domain(events)
        current_title = self._get_current_title(events)
        recent_domains = self._get_recent_domains(events, 5)
        recent_searches = self._get_recent_searches(events)
        typing_content = self._get_typing_context(events)

        # Split stored description from user notes (notes are saved under a [Session Notes] marker)
        _SEP = "\n\n[Session Notes]\n"
        notes = ""
        base_desc = description or ""
        if _SEP in base_desc:
            base_desc, notes = base_desc.split(_SEP, 1)
            base_desc = base_desc.strip()
            notes = notes.strip()

        parts = [f"Task: {task}"]
        if base_desc:
            parts.append(f"Details: {base_desc}")
        if notes:
            # Notes describe what the user intends to do — strong signal for task alignment
            parts.append(f"User notes (what they plan to work on): {notes[:400]}")
        if current_domain:
            parts.append(f"Current site: {current_domain}")
        if current_title:
            parts.append(f"Current page: {current_title}")
        if recent_domains:
            parts.append(f"Recent sites: {', '.join(recent_domains)}")
        if recent_searches:
            parts.append(f"Recent searches: {', '.join(recent_searches)}")
        if typing_content:
            parts.append(f"Typing in: {typing_content}")

        parts.append(f"Tab switches: {int(features.get('tab_switches_total', 0))}")
        parts.append(f"Typing rate: {features.get('typing_rate', 0):.2f}")
        parts.append(f"Pages unrelated to the task: {features.get('off_task_page_ratio', 0):.2f}")

        return " | ".join(parts)

    # ── HELPERS ─────────────────────────────────────────────────────────────
    def _filter_recent(self, events: list[dict], now: datetime) -> list[dict]:
        cutoff = now - timedelta(seconds=self.window_seconds)
        return [e for e in events if self._get_ts(e) and self._get_ts(e) >= cutoff]

    def _effective_url(self, event: dict) -> str:
        """
        Return the best URL for an event.
        HEARTBEAT stores the active tab URL in data.activeUrl, not in the top-level url field,
        so check there too — otherwise the page you're currently on is invisible to domain scoring.
        """
        return (
            event.get("url")
            or event.get("data", {}).get("url")
            or event.get("data", {}).get("activeUrl")
            or ""
        )

    def _get_ts(self, event: dict) -> datetime | None:
        ts = event.get("timestamp")
        if not ts:
            return None
        if isinstance(ts, datetime):
            return ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts
        if isinstance(ts, (int, float)):
            return datetime.fromtimestamp(ts / 1000, tz=timezone.utc)
        if isinstance(ts, str):
            try:
                dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                # DB timestamps are stored as naive UTC and returned without a Z suffix.
                # Attach UTC so comparisons with datetime.now(timezone.utc) don't blow up.
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt
            except Exception:
                return None
        return None

    def _extract_domain(self, url: str) -> str:
        try:
            return urlparse(url).netloc
        except Exception:
            return ""

    def _get_current_domain(self, events: list[dict]) -> str:
        for e in reversed(events):
            url = e.get("url") or e.get("data", {}).get("url", "")
            if url:
                return self._extract_domain(url)
        return ""

    def _get_current_title(self, events: list[dict]) -> str:
        for e in reversed(events):
            title = e.get("page_title") or e.get("data", {}).get("pageTitle", "") or e.get("data", {}).get("activeTitle", "")
            if title:
                return title[:100]
        return ""

    def _get_recent_domains(self, events: list[dict], n: int) -> list[str]:
        seen = []
        for e in reversed(events):
            url = e.get("url") or e.get("data", {}).get("url", "")
            d = self._extract_domain(url)
            if d and d not in seen:
                seen.append(d)
            if len(seen) >= n:
                break
        return seen

    def _get_recent_searches(self, events: list[dict]) -> list[str]:
        return [
            e["data"].get("query", "")
            for e in events
            if e["event_type"] == "SEARCH_PERFORMED" and e.get("data")
        ][-5:]

    def _get_typing_context(self, events: list[dict]) -> str:
        for e in reversed(events):
            if e["event_type"] == "INPUT_FOCUSED" and e.get("data"):
                name = e["data"].get("inputName", "")
                tag = e["data"].get("targetTag", "")
                if name: return f"{tag} '{name}'"
        return ""

    def _empty_context(self, task: str) -> dict:
        return {
            "features": {k: 0 for k in ["hour_of_day", "day_of_week", "tab_switches_per_min", "typing_rate",
                                          "off_task_page_ratio", "on_task_page_ratio", "engagement_score",
                                          "is_idle", "decayed_activity_score", "task_continuity_score",
                                          "off_task_searches"]},
            "text": f"Task: {task} | No recent activity",
            "metadata": {},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
