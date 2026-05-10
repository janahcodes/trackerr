# ◈ Trackerr — Deep Focus Intelligence

A full-stack activity tracking system that captures every user action in Chrome, runs a 4-layer intelligence pipeline, and redirects you to your main task when distraction is detected.

---

## Architecture

```
Chrome Extension (Layer 0 — Raw Collector)
         │  batch events every 3s
         ▼
FastAPI Backend (port 8000)
         │  triggers analysis pipeline
         ▼
Context Builder (port 8001) — Layer 1: Behavioral State
         │  builds features + text
         ├──────────────────────────────────────────────┐
         ▼                    ▼                          ▼
LightGBM (8003)      BGE Embeddings (8002)       vLLM/Llama (8080)
Layer 2: ML Score    Layer 3: Semantic Align     Layer 4: LLM Intent
         │                    │                          │
         └──────────────── Fusion Layer ─────────────────┘
                              │
                    final_score = lgbm×0.5 + (1-embed)×0.25 + llm×0.25
                    if final_score > 0.7 → DISTRACTED
                              │
                    WebSocket broadcast to dashboard + extension
```

---

## Stack

| Layer | Technology |
|---|---|
| Extension | Chrome Manifest V3, JS |
| Backend | FastAPI + PostgreSQL + asyncpg |
| Context Builder | Custom Python service |
| ML Classifier | LightGBM (distraction probability) |
| Embeddings | BAAI/bge-large-en-v1.5 (semantic alignment) |
| LLM Real-time | Llama 3.1 8B via vLLM |
| LLM Offline | Llama 3.1 70B (dataset labeling) |
| Frontend | React + Vite + Recharts |
| Infra | Docker + Redis + Celery |

---

## Quick Start

### 1. Clone & configure

```bash
cp backend/.env.example backend/.env
# Edit backend/.env — set a strong SECRET_KEY
```

### 2. Start infrastructure

```bash
cd docker
docker compose up postgres redis -d
```

### 3. Start backend services

```bash
# Terminal 1 — FastAPI backend
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# Terminal 2 — Context Builder
cd context_builder
pip install -r requirements.txt
uvicorn main:app --reload --port 8001

# Terminal 3 — LightGBM service
cd ml
pip install fastapi uvicorn lightgbm scikit-learn numpy
uvicorn lightgbm_service:app --reload --port 8003

# Terminal 4 — Embedding service (downloads ~1.3GB on first run)
cd ml
pip install fastapi uvicorn sentence-transformers torch
uvicorn embedding_service:app --port 8002
```

### 4. Start dashboard

```bash
cd dashboard
npm install
npm run dev        # runs on http://localhost:3000
```

### 5. (Optional) Start vLLM for LLM reasoning

Requires GPU with ≥16GB VRAM and HuggingFace access token.

```bash
export HF_TOKEN=hf_your_token
docker run --gpus all \
  -v ~/.cache/huggingface:/root/.cache/huggingface \
  -p 8080:8000 \
  -e HUGGING_FACE_HUB_TOKEN=$HF_TOKEN \
  vllm/vllm-openai:latest \
  --model meta-llama/Meta-Llama-3.1-8B-Instruct \
  --dtype bfloat16
```

Without GPU, the system uses rule-based fallbacks (still works well).

### 6. Load the extension

1. Open Chrome → `chrome://extensions`
2. Enable **Developer mode**
3. Click **Load unpacked** → select the `extension/` folder
4. Click the ◈ icon in the toolbar

---

## Using Docker Compose (all services)

```bash
cd docker
cp ../backend/.env.example .env
docker compose up --build
```

Services will start on:
- `http://localhost:3000` — Dashboard
- `http://localhost:8000` — Backend API
- `http://localhost:8001` — Context Builder
- `http://localhost:8002` — Embedding Service
- `http://localhost:8003` — LightGBM Service

---

## Training the LightGBM Model

### Step 1: Label sessions using 70B LLM

```bash
# Using local vLLM 70B
python ml/label_sessions.py \
  --token YOUR_JWT_TOKEN \
  --llm-url http://localhost:8080/v1 \
  --llm-model meta-llama/Meta-Llama-3.1-70B-Instruct

# Or use a hosted API (e.g. Groq free tier)
python ml/label_sessions.py \
  --token YOUR_JWT_TOKEN \
  --llm-url https://api.groq.com/openai/v1 \
  --llm-model llama-3.1-70b-versatile \
  --llm-key YOUR_GROQ_KEY
```

### Step 2: Train the model

```bash
python ml/train_lgbm.py --token YOUR_JWT_TOKEN
```

The model is saved to `ml/models/lgbm_distraction.pkl` and hot-reloaded automatically.

---

## Events Captured

The extension captures 50+ distinct event types:

| Category | Events |
|---|---|
| Navigation | URL changes, tab create/close/switch, SPA navigation, page load |
| Typing | Start/stop, WPM, keystroke count, keyboard shortcuts |
| Input | Focus/blur, form submissions, search queries |
| Media | Play/pause/seek/end, volume, playback speed |
| Engagement | Clicks, scrolling, text selection, copy/paste |
| Idle | Idle state, extended inactivity, window focus/blur |
| Reading | Dwell time, scroll depth, page context, word count |
| Mouse | Cursor movement, hover intent on links |
| Network | History state updates, SPA route changes |
| Session | Heartbeat, session start/stop |

---

## Dashboard Pages

- **Dashboard** — Live event stream, session control, real-time focus score, model breakdown
- **Analytics** — Focus trends, top sites, distraction heatmap by hour, daily productivity
- **Calendar** — Full monthly calendar with tasks, deadlines, focus blocks, reminders
- **Preferences** — Work style, sensitivity, allowed/blocked sites, custom context for LLM

---

## Intelligence Pipeline Detail

### Layer 1 — Context Features (30+ numeric features)
- Time-based: hour of day, event density, time since last activity
- Navigation: tab switches/min, URL changes/min, domain diversity
- Typing: WPM, typing rate, keystroke count
- Engagement: click rate, scroll depth, media playing
- Idle: gaps, inactivity duration, window blur count
- Domain: productive/distraction domain ratios, domain switches
- Temporal decay: exponentially-weighted recent activity score
- Task continuity: title→task keyword overlap score

### Layer 2 — LightGBM
- Binary classifier: distraction probability ∈ [0, 1]
- Trained on 70B-labeled historical sessions
- Heuristic fallback when model not yet trained

### Layer 3 — BGE Embedding Similarity
- Encodes task description and current activity text
- Cosine similarity = semantic alignment score
- High similarity (e.g. "writing essay" ↔ "Google Docs") → focused
- Low similarity (e.g. "writing essay" ↔ "YouTube memes") → distracted

### Layer 4 — Llama 3.1 8B (real-time intent)
- Classifies intent: working | browsing | break | unknown
- Outputs confidence and task_alignment score
- Rule-based fallback when vLLM offline

### Fusion
```
final_score = lightgbm×0.50 + (1-embedding)×0.25 + llm_distraction×0.25
if final_score > 0.70 → DISTRACTED
focus_score = 1 - final_score
```

---

## Production Deployment (VPS)

```bash
# On Hetzner/DigitalOcean — minimum CX31 (8GB RAM) for embedding model
# CX41 (16GB) if running vLLM 8B

# 1. Install Docker
curl -fsSL https://get.docker.com | sh

# 2. Clone repo & configure
git clone your-repo && cd trackerr
cp backend/.env.example backend/.env
# Set strong SECRET_KEY, update CORS origins

# 3. Run all services
cd docker && docker compose up -d --build

# 4. Set up nginx reverse proxy
# 5. Add SSL with certbot
# 6. Configure extension to point to your domain
```

---

## File Structure

```
trackerr/
├── extension/              Chrome Extension (MV3)
│   ├── manifest.json
│   ├── background.js       Service worker — session, tab events, batching
│   ├── content.js          Page-level — typing, clicks, media, scroll
│   ├── popup/              Extension popup
│   └── sidepanel/          Live event feed side panel
├── backend/                FastAPI backend
│   └── app/
│       ├── main.py
│       ├── models.py       SQLAlchemy models
│       ├── database.py
│       └── routers/        events, sessions, users, analytics, calendar, prefs, training
├── context_builder/        Behavioral context service (port 8001)
│   ├── main.py
│   ├── features.py         30+ behavioral feature computation
│   └── pipeline.py         Parallel model orchestration + fusion
├── ml/
│   ├── lightgbm_service.py LightGBM train + inference (port 8003)
│   ├── embedding_service.py BGE-large-en-v1.5 (port 8002)
│   ├── train_lgbm.py       Training CLI
│   └── label_sessions.py   70B offline labeler CLI
├── dashboard/              React + Vite frontend
│   └── src/
│       ├── pages/          Dashboard, Analytics, Calendar, Preferences, Auth
│       ├── components/     Layout (sidebar + nav)
│       └── store/          Zustand stores (auth, session, analytics, calendar, prefs)
└── docker/
    └── docker-compose.yml
```
