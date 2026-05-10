"""
Offline 70B Session Labeler
Uses Llama 3.1 70B (or any strong model) to generate training labels
for the LightGBM classifier from historical session data.

Usage:
    python label_sessions.py --backend-url http://localhost:8000 --token YOUR_TOKEN
    
    Or with a hosted API (OpenAI-compatible):
    python label_sessions.py --token YOUR_TOKEN --llm-url https://api.groq.com/openai/v1 --llm-model llama-3.1-70b-versatile --llm-key YOUR_GROQ_KEY
"""
import asyncio
import argparse
import json
import httpx
import sys

SYSTEM_PROMPT = """You are an expert behavioral analyst. Given a context snapshot from a browser tracking session, determine if the user was distracted from their stated task.

Respond ONLY with valid JSON:
{
  "label": 0.0-1.0,
  "reasoning": "brief explanation"
}

label: 0.0 = deeply focused, 0.5 = ambiguous, 1.0 = clearly distracted

Consider:
- Are they on task-aligned sites/tools?
- Are they actively typing/working vs browsing?
- Do tab switch patterns show distraction?
- Is there media playing unrelated to the task?
"""


async def label_session(session: dict, task: str, llm_url: str, llm_model: str, llm_key: str) -> dict | None:
    context = session.get("contextSnapshot", {})
    features = session.get("features", {})
    text = context.get("text", "")
    meta = context.get("metadata", {})

    prompt = f"""Task: {task}
Context: {text}
Current domain: {meta.get('currentDomain', '?')}
Tab switches/min: {features.get('tab_switches_per_min', 0):.2f}
Typing rate: {features.get('typing_rate', 0):.2f}
Distraction domain ratio: {features.get('distraction_domain_ratio', 0):.2f}

Classify focus state."""

    try:
        headers = {"Content-Type": "application/json"}
        if llm_key:
            headers["Authorization"] = f"Bearer {llm_key}"

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{llm_url}/chat/completions",
                headers=headers,
                json={
                    "model": llm_model,
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": prompt}
                    ],
                    "max_tokens": 100,
                    "temperature": 0.1,
                }
            )
            data = resp.json()
            raw = data["choices"][0]["message"]["content"].strip()
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"): raw = raw[4:]
            result = json.loads(raw)
            return {
                "features": features,
                "label": float(result["label"]),
                "label_source": "llm70b",
                "reasoning": result.get("reasoning", "")
            }
    except Exception as e:
        print(f"   ⚠️  Labeling failed: {e}")
        return None


async def run_labeler(backend_url: str, token: str, llm_url: str, llm_model: str, llm_key: str):
    print("📥 Fetching unlabeled focus states...")
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.get(
            f"{backend_url}/api/training/unlabeled",
            headers={"Authorization": f"Bearer {token}"}
        )
        resp.raise_for_status()
        records = resp.json()

    print(f"   Found {len(records)} records to label")
    labels = []
    for i, record in enumerate(records):
        print(f"   [{i+1}/{len(records)}] Labeling session {record.get('sessionId', '?')[:8]}...")
        result = await label_session(
            record,
            record.get("task", ""),
            llm_url, llm_model, llm_key
        )
        if result:
            result["sessionId"] = record.get("sessionId")
            result["userId"] = record.get("userId")
            labels.append(result)

    if labels:
        print(f"\n💾 Saving {len(labels)} labels to DB...")
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{backend_url}/api/training/labels",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={"labels": labels}
            )
            print(f"   Saved: {resp.json()}")
    else:
        print("⚠️  No labels generated")


def main():
    parser = argparse.ArgumentParser(description="Label sessions using 70B LLM")
    parser.add_argument("--backend-url", default="http://localhost:8000")
    parser.add_argument("--token", required=True)
    parser.add_argument("--llm-url", default="http://localhost:8080/v1", help="vLLM or OpenAI-compatible URL")
    parser.add_argument("--llm-model", default="meta-llama/Meta-Llama-3.1-70B-Instruct")
    parser.add_argument("--llm-key", default="", help="API key if using hosted LLM")
    args = parser.parse_args()
    asyncio.run(run_labeler(args.backend_url, args.token, args.llm_url, args.llm_model, args.llm_key))


if __name__ == "__main__":
    main()
