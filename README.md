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
Chrome can't see other apps, so on its own Trackerr can't tell working in another app from being on your phone. The Mac helper fills that gap, and you never start it yourself:

- `./start.sh` sets it up once (Chrome native messaging; undo with `desktop/uninstall.sh`).
- The moment you leave Chrome during a session, the extension starts it. When you come back, it stops.
- While it runs it reports **only** the name of the app in front when it changes, and whether you have been away from the keyboard, mouse and trackpad for 3 minutes. No window titles, screenshots or typing, and no special Mac permissions.
- You decide which apps count as work or distraction in **Preferences**. Nothing is built in; apps on neither list show as unknown.
- When you come back after being away, it asks what you were doing (phone, break, or thinking/reading). Those answers are training labels for the focus model.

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
python3 -m pytest desktop/tests    # the Mac helper
cd context_builder && pip install -r requirements.txt pytest && pytest
```

## Next
Connect the new extension, richer behaviour signals, a model trained on real sessions, and clearer reasons for each score.
