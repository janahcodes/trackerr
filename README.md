# Trackerr

A focus tracker for Chrome. You say what you are working on, and it watches how you browse, scores your focus, and nudges you when you drift.

```
Chrome extension + Mac helper -> backend (FastAPI, Postgres) -> context builder -> focus score -> dashboard (React)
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

## Work outside Chrome (Mac)
Chrome can't see you in other apps, so on its own Trackerr can't tell working in Notes from being on your phone. The Mac helper fills that gap:

Double-click `desktop/Start Mac helper.command` (or run `python3 desktop/trackerr_helper.py`). Sign in the first time; the login is kept in your Mac's Keychain. Close the window to stop it.

While a session is on, it reports every 15 seconds **only** the name of the app in front and how long since you last touched the keyboard, mouse or trackpad. No window titles, no screenshots, no typing, and no special Mac permissions.

| What it sees | What Trackerr decides |
|---|---|
| A work app such as Notes or VS Code, while you use it | Focused |
| Messages, Music, WhatsApp and similar apps | Distracted |
| No input for 3 minutes, or a locked screen | Away |
| Outside Chrome, helper not running | Unknown: it says so instead of guessing |

When you come back after being away, it asks what you were doing: phone, break, or thinking/reading. Those answers become training labels for the focus model. You choose which apps count as work or distraction in `desktop/my_apps.txt`, made on the first run. It stays on your computer.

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
python3 tests/smoke_test.py    # with Trackerr running: plays browser and desktop sessions, checks privacy
python3 -m pytest desktop/tests
cd context_builder && pip install -r requirements.txt pytest && pytest
```

## Next
Connect the new extension, richer behaviour signals, a model trained on real sessions, and clearer reasons for each score.
