# Trackerr

A focus tracker for Chrome. You say what you are working on, and it watches how you browse, scores your focus, and nudges you when you drift.

```
Chrome extension -> backend (FastAPI, Postgres) -> context builder -> focus score -> dashboard (React)
```

## Run it
You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) and Chrome.

```bash
./start.sh    # the first run downloads and builds, so give it a while
./stop.sh     # stops it and keeps your data
```

1. Open http://localhost:3000 and create an account. It is stored only on your computer.
2. In Chrome open `chrome://extensions`, turn on **Developer mode**, click **Load unpacked** and pick the `extension` folder.
3. Reload the dashboard tab so the extension can sign in.
4. Click the Trackerr icon, type your task and press **Start Tracking**.

## How the score works
| Part | Weight | Looks at |
|---|---|---|
| Behaviour model | 50% | Tab switching, typing, idle time, kinds of sites |
| Task match | 25% | Whether pages and searches fit your task |
| Intent | 25% | Working, browsing or on a break |

No trained model is included yet, so the behaviour model uses hand-written rules. Task match uses keywords unless you start the optional text model with `docker compose --profile full up -d` (about 4 GB of memory). Intent uses rules unless `LLM_URL` points to a language model server.

## What it records
Page addresses and titles, search queries, clicks, scrolling, and typing speed and counts. It does not record what you type into pages. Everything stays in the database on your computer. Avoid private browsing such as banking during a session: page titles can reveal a lot.

## Tests
```bash
python3 tests/smoke_test.py    # with Trackerr running: plays a focused and a distracted session
cd context_builder && pip install -r requirements.txt pytest && pytest
```

## Next
Connect the new extension, richer behaviour signals, a model trained on real sessions, and clearer reasons for each score.
