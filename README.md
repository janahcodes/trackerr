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
Trackerr learns what focus looks like **for you**.

1. **Label it.** On the dashboard, tap *Focused* or *Distracted* whenever you like. After time away from the Mac, your answer (phone, or thinking/reading) is a label too.
2. **Your own model.** Every label retrains a LightGBM model that is yours alone. It learns which sites and apps distract *you* from your labels instead of from fixed lists.
3. **A fair test.** Your model takes over only when it beats the starter rules on labels it was not trained on (4-fold cross-validation, balanced accuracy). The dashboard shows both scores.
4. **Until then: starter rules.** With fewer than 30 labels, or while the starter rules are still more accurate, hand-written rules decide (behaviour signals, task match and intent).

When your model decides, it also says which signals mattered most for that score.

## What it records
Page addresses and titles, search queries, clicks, scrolling, and typing speed and counts. It does not record what you type into pages. Everything stays in the database on your computer. Avoid private browsing such as banking during a session: page titles can reveal a lot.

## Tests
```bash
cd tests && python3 smoke_test.py      # with Trackerr running: browser and desktop sessions, privacy
python3 learning_test.py               # labels 40 sessions and checks that your own model takes over
python3 -m pytest desktop/tests    # the Mac helper
cd context_builder && pip install -r requirements.txt pytest && pytest
```

## Next
Connect the new extension, richer behaviour signals, a model trained on real sessions, and clearer reasons for each score.
