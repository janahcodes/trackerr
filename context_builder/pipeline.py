"""
Pipeline Orchestrator
Runs all intelligence layers in parallel and fuses into final decision.

Layer 1: Context Builder (features.py) — already called before this
Layer 2: LightGBM ML Model
Layer 3: BGE Embedding similarity
Layer 4: LLM Reasoning (Llama 3.1 8B via vLLM)
Fusion: weighted combination → final distraction score
"""
import asyncio

import clock
import steady
import task_match
import httpx
import logging
import json
import math
import os
from datetime import datetime, timezone
from typing import Any

from features import ContextFeatureBuilder
from activity import current_activity

logger = logging.getLogger(__name__)

# Service URLs
BACKEND_DB_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
EMBEDDING_URL = os.getenv("EMBEDDING_URL", "http://localhost:8002")
VLLM_URL = os.getenv("LLM_URL", "http://localhost:8080/v1")
LGB_URL = os.getenv("LGBM_URL", "http://localhost:8003")
INTERNAL_TOKEN = os.getenv("INTERNAL_TOKEN", "")

# Fusion weights
W_LIGHTGBM = 0.50
W_EMBEDDING = 0.25
W_LLM = 0.25
DISTRACTION_THRESHOLD = 0.62  # lowered from 0.70 — 0.70 required near-worst-case on all three models simultaneously

feature_builder = ContextFeatureBuilder()


async def run_pipeline(session_id: str, user_id: str, latest_data: dict) -> dict:
    """
    Full analysis pipeline:
    1. Fetch recent events from DB
    2. Build context (features + text)
    3. Run LightGBM, Embeddings, LLM in parallel
    4. Fuse scores
    5. Persist FocusState
    6. Return result for WebSocket broadcast
    """
    try:
        # ── Step 1: Fetch context ────────────────────────────────────────────
        events, session_info, preferences = await asyncio.gather(
            fetch_recent_events(session_id),
            fetch_session_info(session_id),
            fetch_user_preferences(user_id),
            return_exceptions=True
        )
        if isinstance(events, Exception): events = []
        if isinstance(session_info, Exception): session_info = {}
        if isinstance(preferences, Exception): preferences = {}

        task = session_info.get("task", "")
        task_desc = session_info.get("description", "")

        # ── Step 2: Build context ────────────────────────────────────────────
        now = clock.not_before(datetime.now(timezone.utc), (feature_builder._get_ts(e) for e in events))
        context = feature_builder.build(events, now=now, task=task, task_description=task_desc, preferences=preferences)
        features = context["features"]
        text = context["text"]
        # Which part of the task you are on (Writing, Shopping...), so your model can learn
        # things like "writing without typing for a while" from your labels.
        activity = current_activity(events, preferences, int(now.timestamp() * 1000))
        context.setdefault("metadata", {})["activity"] = activity

        # ── Step 3: Parallel model execution ────────────────────────────────
        lgbm_result, embed_result, llm_result = await asyncio.gather(
            run_lightgbm(features, user_id, context.get("metadata", {})),
            run_embedding_similarity(text, task, features),
            run_llm_reasoning(text, task, features, preferences),
            return_exceptions=True
        )

        # Fallback values if a model fails
        model_out = lgbm_result if isinstance(lgbm_result, dict) else {"distraction_probability": 0.5, "source": "starter", "reasons": []}
        lgbm_score = float(model_out["distraction_probability"])
        embed_alignment = embed_result if isinstance(embed_result, float) else 0.5
        llm_data = llm_result if isinstance(llm_result, dict) else {"intent": "unknown", "confidence": 0.5, "task_alignment": 0.5, "explanation": "Model unavailable"}

        # Outside the browser, page text says nothing about the current activity.
        if desktop_intent(features):
            embed_alignment = 0.5

        llm_intent_alignment = 1.0 - llm_data.get("task_alignment", 0.5)

        # ── Step 4: Fusion ───────────────────────────────────────────────────
        final_score = (
            lgbm_score * W_LIGHTGBM +
            (1.0 - embed_alignment) * W_EMBEDDING +   # low alignment = high distraction
            llm_intent_alignment * W_LLM
        )
        final_score = max(0.0, min(1.0, final_score))
        is_distracted = final_score > DISTRACTION_THRESHOLD
        starter_distracted = is_distracted  # kept, so your model can be compared with the starter rules

        # Once your own model beats the starter rules, it decides on its own.
        if model_out["source"] == "personal":
            final_score = lgbm_score
            is_distracted = final_score > 0.5
            reasons = ", ".join(model_out.get("reasons") or []) or "your past labels"
            llm_data = {**llm_data, "intent": "distracted" if is_distracted else "focused",
                        "explanation": f"Your model, based mostly on: {reasons}"}
        # Steadier: smooth over the last minute and switch "distracted" on and off at two levels.
        raw_score, raw_distracted = final_score, is_distracted    # this moment on its own
        final_score, is_distracted = steady.update(
            session_id, raw_score, datetime.now(timezone.utc).timestamp(),
            0.5 if model_out["source"] == "personal" else DISTRACTION_THRESHOLD)
        focus_score = 1.0 - final_score

        result = {
            "sessionId": session_id,
            "userId": user_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "finalScore": round(final_score, 4),
            "rawScore": round(raw_score, 4),
            "focusScore": round(focus_score, 4),
            "isDistracted": is_distracted,
            "lightgbmScore": round(lgbm_score, 4),
            "embeddingAlignment": round(embed_alignment, 4),
            "llmIntentAlignment": round(llm_intent_alignment, 4),
            "intent": llm_data.get("intent", "unknown"),
            "explanation": llm_data.get("explanation", ""),
            "confidence": llm_data.get("confidence", 0.5),
            "taskAlignment": llm_data.get("task_alignment", 0.5),
            "contextSnapshot": {
                "text": text[:500],
                "topFeatures": get_top_features(features),
                "metadata": context.get("metadata", {}),
                # What a "right / wrong" label on this score will train on.
                "features": numeric_features(features),
                "domain": context.get("metadata", {}).get("currentDomain", ""),
                "app": features.get("desktop_app_name", ""),
                "activity": activity,
                "starterDistracted": starter_distracted,
                "rawScore": round(raw_score, 4),          # before smoothing
                "rawDistracted": raw_distracted,
                "model": model_out["source"],
            }
        }

        # ── Step 5: Persist to DB ────────────────────────────────────────────
        asyncio.create_task(persist_focus_state(result))

        return result

    except Exception as e:
        logger.error(f"Pipeline error: {e}", exc_info=True)
        return {
            "sessionId": session_id,
            "focusScore": 0.5,
            "isDistracted": False,
            "intent": "unknown",
            "explanation": f"Pipeline error: {str(e)}",
            "error": True
        }


# ── LAYER 2: LightGBM ────────────────────────────────────────────────────────
async def run_lightgbm(features: dict, user_id: str = "", metadata: dict | None = None) -> dict:
    """
    Asks the model service: your own model if it is ready, otherwise the starter rules.
    Returns {distraction_probability, source, reasons}.
    """
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(f"{LGB_URL}/predict_user", json={"userId": user_id, "features": numeric_features(features),
                                         "domain": (metadata or {}).get("currentDomain", ""),
                                         "app": features.get("desktop_app_name", ""),
                                         "activity": (metadata or {}).get("activity", "")})
            resp.raise_for_status()
            return resp.json()
    except Exception as e:
        logger.debug(f"Model service unavailable, using heuristic: {e}")
        return {"distraction_probability": _heuristic_score(features), "source": "starter", "reasons": []}


def numeric_features(features: dict) -> dict:
    """The model service only accepts numbers, so text features such as top_domain are left out."""
    return {k: float(v) for k, v in features.items()
            if isinstance(v, (int, float)) and math.isfinite(v)}


def _heuristic_score(features: dict) -> float:
    """Fallback rule-based score when LightGBM isn't running."""
    score = 0.0
    score += min(0.30, features.get("tab_switches_per_min", 0) * 0.10)
    score += features.get("off_task_page_ratio", 0) * 0.30
    score += (1.0 - features.get("on_task_page_ratio", 0)) * 0.06
    score += features.get("is_idle", 0) * 0.18
    # Task continuity is the primary task-relevance signal — weight heavily
    score += (1.0 - features.get("task_continuity_score", 0.5)) * 0.28
    # Off-task searches are explicit intent signals
    score += min(0.18, features.get("off_task_searches", 0) * 0.09)
    score -= features.get("typing_rate", 0) * 0.07   # typing suggests activity
    score -= features.get("engagement_score", 0) * 0.07
    return max(0.0, min(1.0, score))


# ── LAYER 3: Embeddings ──────────────────────────────────────────────────────
async def run_embedding_similarity(activity_text: str, task: str, features: dict | None = None) -> float:
    """How well the current activity matches the task, 0 to 1 (high = focused).
    Uses the optional large embedding service when it runs; otherwise the small local text model's
    page match (task_match.py), centred on its measured cut-off between on and off task."""
    if not task:
        return 0.5
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(f"{EMBEDDING_URL}/similarity", json={"text_a": task, "text_b": activity_text})
            resp.raise_for_status()
            return float(resp.json()["similarity"])
    except Exception as e:
        logger.debug(f"Embedding service unavailable: {e}")
    sim = (features or {}).get("task_match_mean")
    if sim is None or not (features or {}).get("on_task_page_ratio", 0) + (features or {}).get("off_task_page_ratio", 0):
        return 0.5   # no pages to judge
    # The activity text starts with the task itself, so comparing words with it always looked on task.
    return 1 / (1 + math.exp(-(sim - task_match.CUT) / 0.05))


# ── LAYER 4: LLM Reasoning ───────────────────────────────────────────────────
LLM_SYSTEM_PROMPT = """You are a productivity analysis AI. Given a user's current browsing context and their stated task, classify their focus state.

CORE RULE — classify by TASK RELEVANCE, not domain prestige:
- A "productive" tool (ChatGPT, Google, Wikipedia) is still a DISTRACTION if the user is using it for something unrelated to their task.
- Example: task = "politics paper" → using ChatGPT to write about politics = working; using ChatGPT to generate memes = browsing.
- Example: task = "politics paper" → googling "senate hearing" = working; googling "best sneakers 2024" = browsing.
- Neutral domains (Google, Wikipedia) are only "working" if the *content* relates to the task.
- Only classify as "working" if there is clear evidence the current activity supports the stated task.
- When in doubt and task alignment is low, prefer "browsing" over "working".

If a USER PROFILE block is provided in the user message, you MUST tailor your reasoning to it:
- Sites in "Always-productive sites" should NEVER be classified as distractions for this user.
- Sites in "Always-distracting sites" should be classified as distractions even if the activity looks neutral.
- Use work type, biggest-distraction triggers, music habits, etc. to disambiguate edge cases (e.g. lo-fi YouTube tabs are not distractions for a user who works to lo-fi music).
- Mention the profile reason in `explanation` when it changes the verdict.

Respond ONLY with valid JSON in this exact format:
{
  "intent": "working" | "browsing" | "break" | "unknown",
  "explanation": "one short sentence",
  "confidence": 0.0-1.0,
  "task_alignment": 0.0-1.0
}

intent meanings:
- working: clearly focused on the stated task
- browsing: unfocused or off-task browsing (even on neutral/productive-looking sites)
- break: deliberate rest or entertainment
- unknown: genuinely not enough signal

task_alignment: how well current activity aligns with stated task (1.0 = perfect match, 0.0 = completely unrelated)"""


def _build_user_profile(prefs: dict) -> str:
    """Build a personalized user-profile block to inject into the LLM prompt.
    Combines the structured advanced questionnaire (`profileData`) with the
    free-form `customContext` and a few key prefs."""
    if not prefs: return ""
    lines = []
    if prefs.get("primaryWorkType"): lines.append(f"Primary work type: {prefs['primaryWorkType']}")
    if prefs.get("workStyle"):       lines.append(f"Work style: {prefs['workStyle']}")
    if prefs.get("distractionSensitivity"): lines.append(f"Sensitivity: {prefs['distractionSensitivity']}")
    if prefs.get("allowedSites"):    lines.append(f"Always-productive sites for this user: {', '.join(prefs['allowedSites'])}")
    if prefs.get("blockedSites"):    lines.append(f"Always-distracting sites for this user: {', '.join(prefs['blockedSites'])}")
    pd = prefs.get("profileData") or {}
    if isinstance(pd, dict):
        for k, v in pd.items():
            if v is None or v == "" or v == [] or v == {}: continue
            label = k.replace("_", " ")
            if isinstance(v, list): v = ", ".join(map(str, v))
            lines.append(f"{label}: {v}")
    if prefs.get("customContext"):   lines.append(f"User notes: {prefs['customContext']}")
    if not lines: return ""
    return "USER PROFILE (use this to disambiguate ambiguous activity):\n" + "\n".join(f"- {ln}" for ln in lines) + "\n\n"


async def run_llm_reasoning(text: str, task: str, features: dict, preferences: dict | None = None) -> dict:
    """
    Calls Llama 3.1 8B via vLLM for intent classification.
    Personalised by the user's preferences/profile when available.
    """
    profile_block = _build_user_profile(preferences or {})
    prompt = f"{profile_block}Task: {task}\n\nCurrent activity: {text}\n\nClassify focus state for THIS user, taking the profile into account."
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"{VLLM_URL}/chat/completions",
                json={
                    "model": "meta-llama/Meta-Llama-3.1-8B-Instruct",
                    "messages": [
                        {"role": "system", "content": LLM_SYSTEM_PROMPT},
                        {"role": "user", "content": prompt}
                    ],
                    "max_tokens": 150,
                    "temperature": 0.1,
                }
            )
            data = resp.json()
            raw = data["choices"][0]["message"]["content"].strip()
            # Strip markdown fences if present
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
            return json.loads(raw)
    except json.JSONDecodeError as e:
        logger.warning(f"LLM JSON parse error: {e}")
        return _rule_based_intent(features, task)
    except Exception as e:
        logger.debug(f"LLM unavailable: {e}")
        return _rule_based_intent(features, task)


def desktop_intent(features: dict) -> dict | None:
    """Decides when you are away or outside the browser. None means: use the browser rules."""
    if features.get("system_locked") and features.get("system_idle_s", 0) >= AWAY_AFTER_S:
        return {"intent": "away", "explanation": "Screen is locked",
                "confidence": 0.8, "task_alignment": 0.2}
    if features.get("system_idle_s", 0) >= AWAY_AFTER_S:
        minutes = round(features["system_idle_s"] / 60)
        return {"intent": "away", "explanation": f"No keyboard or mouse for about {minutes} min",
                "confidence": 0.7, "task_alignment": 0.2}
    if not features.get("desktop_active"):
        if not features.get("chrome_focused", 1) and features.get("outside_chrome_s", 0) >= 60:
            minutes = max(1, round(features["outside_chrome_s"] / 60))
            return {"intent": "elsewhere",
                    "explanation": f"Outside Chrome for {minutes} min, app unknown (Mac helper not set up: run ./start.sh)",
                    "confidence": 0.4, "task_alignment": 0.5}
        return None
    if features.get("desktop_in_browser"):
        return None
    minutes = round(features.get("desktop_idle_s", 0) / 60)
    if features.get("desktop_locked"):
        return {"intent": "away", "explanation": "Screen is locked",
                "confidence": 0.8, "task_alignment": 0.2}
    if features.get("desktop_away"):
        return {"intent": "away", "explanation": f"No keyboard or mouse for about {minutes} min",
                "confidence": 0.7, "task_alignment": 0.2}
    app = features.get("desktop_app_name") or "another app"
    if features.get("desktop_distraction_app"):
        return {"intent": "browsing", "explanation": f"Using {app}, one of your distraction apps",
                "confidence": 0.75, "task_alignment": 0.1}
    if features.get("desktop_work_app"):
        return {"intent": "working", "explanation": f"Working in {app}, one of your work apps",
                "confidence": 0.75, "task_alignment": 0.8}
    return {"intent": "elsewhere",
            "explanation": f"Using {app}. Add it to your work or distraction apps in Preferences",
            "confidence": 0.4, "task_alignment": 0.5}


AWAY_AFTER_S = 180


def _rule_based_intent(features: dict, task: str) -> dict:
    """
    Fallback rule-based intent classification (used when vLLM is unavailable).

    Key principle: classification is driven by TASK RELEVANCE, not domain category.
    A neutral or even "productive" domain is still a distraction if it has nothing
    to do with the stated task. Search queries and page titles are the ground truth.
    """
    # Share of recent pages the text model finds unrelated / related to the task (no site lists).
    distraction_ratio = features.get("off_task_page_ratio", 0)
    productive_ratio  = features.get("on_task_page_ratio", 0)
    typing_rate       = features.get("typing_rate", 0)
    task_cont         = features.get("task_continuity_score", 0.5)
    off_task_s        = features.get("off_task_searches", 0)
    is_idle           = features.get("is_idle", 0)
    engagement        = features.get("engagement_score", 0)
    tab_switches      = features.get("tab_switches_per_min", 0)
    decayed           = features.get("decayed_activity_score", 0)
    keystroke_count   = features.get("keystroke_count", 0)
    has_task          = bool(task and task.strip())

    # ── Outside the browser (Mac helper): the app in front matters most ──────
    desktop = desktop_intent(features)
    if desktop:
        return desktop

    # ── Clear distraction domain FIRST — passive watching counts as distraction ─
    # Checking this before the idle gate is critical: a user watching YouTube
    # has is_idle=1 (no keyboard input) but is NOT on a break.
    if distraction_ratio > 0.5:
        pct = int(distraction_ratio * 100)
        return {"intent": "browsing",
                "explanation": f"{pct}% of recent pages look unrelated to your task",
                "confidence": 0.85, "task_alignment": 0.10}

    # ── Off-task searches: explicit intent signal — check before idle gate too ─
    if off_task_s >= 1 and has_task and task_cont < 0.35:
        return {"intent": "browsing",
                "explanation": "Recent searches are unrelated to the stated task",
                "confidence": 0.75, "task_alignment": max(0.05, task_cont)}

    # ── Idle / break — only when NOT passively on an off-task domain ──────────
    if is_idle:
        # Idle but on a distraction domain, or task continuity is very low → passive distraction
        if distraction_ratio > 0.2 or (has_task and task_cont < 0.15):
            return {"intent": "browsing",
                    "explanation": "Passively consuming off-task content (idle but on unrelated site)",
                    "confidence": 0.72, "task_alignment": max(0.05, task_cont)}
        return {"intent": "break", "explanation": "No active input detected — user is idle",
                "confidence": 0.82, "task_alignment": 0.1}

    # ── Rapid tab-hopping (regardless of domain) ─────────────────────────────
    if tab_switches > 4:
        return {"intent": "browsing",
                "explanation": f"Switching tabs rapidly ({tab_switches:.1f}/min) — scattered browsing pattern",
                "confidence": 0.68, "task_alignment": 0.25}

    # ── Active typing: strong focus signal BUT only if activity aligns with task
    #    (prevents labelling "googling random things" as working just because typing)
    if keystroke_count > 20 or typing_rate > 0.15:
        # Typing on a distraction domain → still browsing
        if distraction_ratio > 0.4:
            return {"intent": "browsing",
                    "explanation": "Typing, but mostly on pages unrelated to your task",
                    "confidence": 0.70, "task_alignment": 0.15}
        if task_cont >= 0.3 or productive_ratio > 0.3 or not has_task:
            explanation = "Actively typing" + (" on task-related content" if task_cont > 0.4 else "")
            return {"intent": "working", "explanation": explanation,
                    "confidence": 0.78, "task_alignment": max(0.55, task_cont)}
        elif off_task_s >= 1:
            # Typing but the searches clearly show off-task intent
            return {"intent": "browsing",
                    "explanation": "Typing, but searches indicate off-task activity",
                    "confidence": 0.62, "task_alignment": task_cont}
        else:
            # Typing with unclear task alignment — lean working but low confidence
            return {"intent": "working", "explanation": "Actively typing (task alignment unclear)",
                    "confidence": 0.50, "task_alignment": max(0.35, task_cont)}

    # ── Low task alignment with enough activity to signal off-task browsing ───
    # E.g. researching something completely different on a neutral site like Google.
    if has_task and task_cont < 0.20 and decayed > 0.12 and distraction_ratio < 0.4:
        return {"intent": "browsing",
                "explanation": "Current activity doesn't appear related to the stated task",
                "confidence": 0.60, "task_alignment": task_cont}

    # ── Productive domains + engagement + some task alignment ────────────────
    if productive_ratio > 0.3 and engagement > 0.1:
        return {"intent": "working", "explanation": "Engaged with pages that match your task",
                "confidence": 0.65, "task_alignment": max(0.5, task_cont)}

    # ── Task continuity: pages and searches align with stated task ────────────
    if task_cont > 0.4:
        return {"intent": "working",
                "explanation": "Current pages and searches align with the stated task",
                "confidence": 0.65, "task_alignment": task_cont}

    # ── Some distraction domains but not dominant ─────────────────────────────
    if distraction_ratio > 0.2:
        return {"intent": "browsing", "explanation": "Some pages look unrelated to your task",
                "confidence": 0.58, "task_alignment": 0.30}

    # ── Moderate activity, low signals both ways ──────────────────────────────
    if decayed > 0.25 and distraction_ratio < 0.15 and task_cont > 0.15:
        return {"intent": "working", "explanation": "Active browsing, moderate task alignment",
                "confidence": 0.48, "task_alignment": max(0.4, task_cont)}

    # ── Almost no activity ────────────────────────────────────────────────────
    if decayed < 0.05:
        return {"intent": "break", "explanation": "Very little activity detected",
                "confidence": 0.52, "task_alignment": 0.2}

    # ── Final fallback ────────────────────────────────────────────────────────
    return {"intent": "working", "explanation": "Low activity — monitoring",
            "confidence": 0.38, "task_alignment": 0.5}


# ── DB HELPERS ───────────────────────────────────────────────────────────────
def _normalize_event(e: dict) -> dict:
    """
    The events API returns camelCase keys (eventType, pageTitle, sessionId).
    ContextFeatureBuilder expects snake_case (event_type, page_title, session_id).
    Normalise at the fetch boundary so the feature builder doesn't need to change.
    """
    return {
        "event_type": e.get("eventType") or e.get("event_type", ""),
        "timestamp":  e.get("timestamp"),
        "url":        e.get("url"),
        "domain":     e.get("domain"),
        "page_title": e.get("pageTitle") or e.get("page_title"),
        "data":       e.get("data") or {},
        "session_id": e.get("sessionId") or e.get("session_id"),
    }

async def fetch_recent_events(session_id: str, limit: int = 2000, types: set[str] | None = None) -> list[dict]:
    """The newest events of a session. 2000 is enough for the 60-minute window; types keeps only those kinds."""
    params = {"session_id": session_id, "limit": limit}
    if types:
        params["types"] = sorted(types)
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(
                f"{BACKEND_DB_URL}/api/events/",
                params=params,
                headers={"Authorization": f"Bearer {INTERNAL_TOKEN}"}
            )
            if resp.status_code == 200:
                return [_normalize_event(e) for e in resp.json()]
            return []
    except Exception:
        return []


async def fetch_silences(session_id: str, min_s: int, now_ms: int) -> tuple[list[tuple[int, int]], int]:
    """(start, end) of every stretch with no events at all, including one that is still going on.
    Also now, corrected: see clock.py."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(
                f"{BACKEND_DB_URL}/api/events/silences",
                params={"session_id": session_id, "min_s": min_s},
                headers={"Authorization": f"Bearer {INTERNAL_TOKEN}"}
            )
            resp.raise_for_status()
            body = resp.json()
    except Exception:
        return [], now_ms
    now_ms = max(now_ms, body["last"] or 0)
    found = [(g["start"], g["end"]) for g in body["silences"]]
    if body["last"] and now_ms - body["last"] >= min_s * 1000:
        found.append((body["last"], now_ms))
    return found, now_ms


async def fetch_session_info(session_id: str) -> dict:
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(
                f"{BACKEND_DB_URL}/api/sessions/{session_id}",
                headers={"Authorization": f"Bearer {INTERNAL_TOKEN}"}
            )
            return resp.json() if resp.status_code == 200 else {}
    except Exception:
        return {}


async def fetch_user_preferences(user_id: str) -> dict:
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(
                f"{BACKEND_DB_URL}/api/preferences",
                headers={"Authorization": f"Bearer {INTERNAL_TOKEN}", "X-User-Id": user_id}
            )
            return resp.json() if resp.status_code == 200 else {}
    except Exception:
        return {}


async def persist_focus_state(result: dict):
    """Write FocusState record to DB via backend."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.post(
                f"{BACKEND_DB_URL}/api/sessions/{result['sessionId']}/focus-state",
                json=result,
                headers={"Authorization": f"Bearer {INTERNAL_TOKEN}"}
            )
    except Exception as e:
        logger.debug(f"Failed to persist focus state: {e}")


def get_top_features(features: dict) -> dict:
    important = [
        "tab_switches_per_min", "off_task_page_ratio", "on_task_page_ratio",
        "typing_rate", "is_idle", "task_continuity_score", "off_task_searches",
        "engagement_score", "decayed_activity_score"
    ]
    return {k: round(float(features.get(k, 0)), 3) for k in important}
