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
2. **Your own model.** Every label retrains a LightGBM model that is yours alone. It learns which sites and apps distract *you* from your labels instead of from fixed lists. It sees your behaviour over the last 1, 5, 15 and 60 minutes (typing, tab switching, pages, clicks, how much of the time you were active) and how the last minute compares with the last 15, so it can tell a quick check of something from a slow drift away from the task.
3. **A fair test.** Your model takes over only when it beats the starter rules on labels it was not trained on (4-fold cross-validation, balanced accuracy). The dashboard shows both scores.
4. **Until then: starter rules.** With fewer than 30 labels, or while the starter rules are still more accurate, starter rules decide from behaviour signals and how well your pages match your task. There are no built-in lists of "good" or "bad" sites: the same small text model as the side panel judges whether each page fits the task you typed, so a YouTube lecture can be on task and a GitHub repo off task.
5. **Steady, not jumpy.** The score shown is smoothed over about the last minute, and "distracted" switches on above one level and off only below a lower one. A 20-second look at something else does not raise an alarm; staying off task does, within about a minute.

**Does a page fit the task?** On 96 made-up task and page pairs (`context_builder/tests/task_pairs.py`), the cut-off was chosen on six tasks and scored on the other six:

| Method | Balanced accuracy on unseen tasks |
|---|---|
| Shared words with the task (before) | 0.69 |
| Built-in site lists (before) | 0.65 |
| Text model, similarity to the task (now) | 0.92 |

All four of its mistakes called an on-task page off task (for example a Khan Academy page on SN1 reactions while studying organic chemistry), which is why the smoothing above matters.

When your model decides, it also says which signals mattered most for that score.

## What you are doing, in the side panel
The side panel shows which part of your task you are on, one line per change: *Writing*, *Researching*, *Shopping*...

- A small text model (bge-small-en-v1.5, about 67 MB, runs on your computer) turns the page title or app name into numbers, and a classifier trained on made-up examples plus your corrections picks the activity. Writing in Google Docs and writing in Word are both *Writing*.
- **When it is not sure, it says so**: the line shows the site or app name (*github.com*, *Finder*) and *tap to name it*, instead of a wrong guess.
- A locked screen or time away is *Away*. Trackerr's own pages and Chrome's new tab and settings pages are not lines.
- Going back and forth between tabs for the same thing stays one line; detours shorter than 20 seconds are ignored.
- The current line shows *paused N min* when you have not typed, scrolled or clicked in Chrome for a while.
- Tap a line to correct it. Corrections count five times as much as the starting examples, and win outright on pages that look the same.
- Edit the list of activities in Preferences. The default list is only a starting point.
- The current activity is saved with every score, so your own model (above) can learn from it.

**How well it works** (made-up test set of 88 titles and apps, never used for training, `context_builder/tests/eval_activity.py`):

| Approach | Right | Wrong | Not sure |
|---|---|---|---|
| Closest description, all-MiniLM-L6-v2 (step 6) | 60 | 28 | 0 |
| Trained classifier, all-MiniLM-L6-v2 | 50 | 3 | 35 |
| Nearest examples, bge-small-en-v1.5 | 56 | 7 | 25 |
| **Trained classifier, bge-small-en-v1.5 (now)** | **61** | **1** | **26** |

The "not sure" cut-off is chosen by cross-validation on the training examples (names an activity only where it was right at least 9 times in 10), not on the test set. Made-up titles are easier than real ones; real accuracy depends on your corrections.

The dashboard's live feed still shows every event.

## Privacy and your data

- **Never recorded:** what you type (keys are counted, never read), what you copy, paste or select (only its length), and the text of pages. `backend/tests/test_extension_privacy.py` checks every message the extension sends, so a change that leaked text would fail the tests.
- **Take your data:** Privacy → Download my data gives one JSON file with everything kept about you (never the password hash).
- **Delete everything:** Privacy → Delete my account asks for your password again, then removes your account, sessions, events, scores, labels and your personal model file.
- **Accounts:** passwords need at least 10 characters and can't be common or contain your name; after 5 wrong passwords, that email waits 15 minutes.
- Trackerr runs on your own computer. Nothing goes to an outside company unless you point the optional `LLM_URL` setting at an online service.

## This week, and what pulls you away

The Analytics page compares the last 7 days with the 7 before (average focus, time in sessions, sessions, share of time distracted), and shows **what pulls you away**: the share of distracted moments by what you were doing, using the side panel's activity names (Shopping, Social media) or the app outside Chrome. All charts group by your local day and hour (they used to use UTC days, so an evening session landed on tomorrow).

## Your day by activity
The Analytics page adds up your day from the side panel's activity lines: minutes of Writing, Reading, Shopping and so on, across every session that day, with each session broken down below. Sessions of any normal length are read from the start: heartbeats, most of what the extension sends, are left out of the query, because with them a session longer than about 1 hour 50 lost its beginning. A page left open with no typing, scrolling or clicking counts as **Paused**, not as the activity, and a session stops counting when you stop it. When the computer sleeps or Chrome is closed (no signal at all for 5 minutes, not even the extension's check-in every few seconds), that time is **Away**, not the page that was left open. Times come from Chrome on your computer, because Docker's clock can fall behind after sleep. The length of a session, on the dashboard and in the weekly comparison, leaves the time asleep out in the same way, and a session nobody stopped ends at its last event. Time the model was not sure about shows as **Not named yet**; naming those lines in the side panel teaches it.

## What it records
Page addresses and titles, search queries, clicks, scrolling, and typing speed and counts. It does not record what you type into pages. Everything stays in the database on your computer. Avoid private browsing such as banking during a session: page titles can reveal a lot.

## Tests
```bash
./test.sh       # every test; the end-to-end ones also run when Trackerr is running (./start.sh)
```

Or one at a time:
```bash
cd tests && python3 smoke_test.py      # with Trackerr running: browser and desktop sessions, privacy
python3 learning_test.py               # labels 40 sessions and checks that your own model takes over
python3 session_time_test.py           # a closed lid or a forgotten session is not focus time
python3 activity_test.py               # side panel activities: Docs + Word = Writing, shopping, corrections
python3 -m pytest desktop/tests        # the Mac helper
cd backend && python3 -m pytest tests  # settings: refuses an example or short SECRET_KEY
python3 -m pytest ml/tests             # your model file is never half-saved, and a slow older training never replaces a newer one
cd context_builder && pip install -r requirements.txt pytest && pytest
```

`./test.sh` uses `.venv` when it exists, and tells you what to install when something is missing. The made-up accounts the end-to-end tests create are deleted when each test ends.

The same tests run on GitHub Actions for every pull request (`.github/workflows/tests.yml`): unit tests, a dashboard build, and the end-to-end tests against a fresh copy started with random secrets. The backend will not start with a missing, example or short `SECRET_KEY`; `./start.sh` creates a random one.

## Next
Connect the new extension, richer behaviour signals, a model trained on real sessions, and clearer reasons for each score.
