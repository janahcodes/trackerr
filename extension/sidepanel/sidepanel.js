// sidepanel.js
const BACKEND = 'http://localhost:8000';
const DASH = 'http://localhost:3000/';
let stats = { events:0, switches:0, distractions:0, start:null };
let pollInt = null, statsInt = null, pollEventsInt = null, lastEventTs = 0;
let stickyDistracted = false; // stays true until focus genuinely recovers above 60%
const MAX = 200;

// Events shown in the feed (same set as the dashboard display filter)
const FEED_EVENTS = new Set([
  'TAB_CREATED','TAB_CLOSED','TAB_SWITCHED','URL_CHANGED',
  'TYPING_STOPPED','WINDOW_BLURRED','WINDOW_FOCUSED','EXTENDED_INACTIVITY','DESKTOP_ACTIVITY',
]);

function showView(name) {
  const s = document.getElementById('viewStart');
  const a = document.getElementById('viewActive');
  if (name === 'start') {
    s.classList.remove('hidden'); a.classList.add('hidden');
    document.getElementById('sDot').classList.remove('active');
    document.getElementById('sTxt').textContent = 'Idle';
  } else {
    s.classList.add('hidden'); a.classList.remove('hidden');
    document.getElementById('sDot').classList.add('active');
    document.getElementById('sTxt').textContent = 'Tracking';
  }
}

document.querySelectorAll('.tab').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(c => c.classList.add('hidden'));
    btn.classList.add('active');
    document.getElementById(`tab-${btn.dataset.tab}`).classList.remove('hidden');
  });
});

document.getElementById('btnDash').onclick = () => chrome.tabs.create({ url: DASH });

document.getElementById('btnStart').onclick = async () => {
  const task = document.getElementById('taskIn').value.trim() || 'Focus session';
  const desc = document.getElementById('taskDescIn').value.trim();
  const btn = document.getElementById('btnStart');
  const txt = document.getElementById('sbTxt');
  btn.disabled = true; txt.textContent = 'Starting...';
  try {
    const resp = await chrome.runtime.sendMessage({ type: 'START_SESSION', payload: { task, description: desc } });
    if (resp?.ok) {
      await chrome.storage.local.set({ currentTask: task, taskDescription: desc, sessionStartTime: Date.now() });
      document.getElementById('tName').textContent = task;
      document.getElementById('tDesc').textContent = desc;
      stats = { events:0, switches:0, distractions:0, start: Date.now() };
      lastEventTs = Date.now();
      showView('active');
      startEventPoll();
      startPoll(resp.sessionId);
      startStatsTimer();
      initNotes(resp.sessionId);
    } else {
      btn.disabled = false; txt.textContent = 'Start Tracking';
    }
  } catch(e) {
    console.error('[sidepanel] START_SESSION error:', e);
    btn.disabled = false; txt.textContent = 'Start Tracking';
  }
};

async function stop() {
  clearInterval(pollInt); clearInterval(statsInt); clearInterval(pollEventsInt);
  clearTimeout(notesSaveTimer);
  lastEventTs = 0; stickyDistracted = false;
  // Flush any unsaved notes before stopping
  if (currentSessionId) await saveNotes(currentSessionId);
  currentSessionId = null;
  await chrome.runtime.sendMessage({ type: 'STOP_SESSION' });
  const notesArea = document.getElementById('notesArea');
  if (notesArea) notesArea.value = '';
  document.getElementById('feed').innerHTML = '<div class="feed-empty">Tracking your activity...</div>';
  document.getElementById('taskIn').value = '';
  document.getElementById('taskDescIn').value = '';
  document.getElementById('sbTxt').textContent = 'Start Tracking';
  document.getElementById('btnStart').disabled = false;
  stats = { events:0, switches:0, distractions:0, start:null };
  showView('start');
}
document.getElementById('btnStop').onclick = stop;
document.getElementById('btnStop2').onclick = stop;
document.getElementById('btnClear').onclick = () => {
  clearedAt = Date.now();
  document.getElementById('feed').innerHTML = '<div class="feed-empty">Feed cleared</div>';
};

// Notes — save to backend (debounced) and use for pipeline context
let notesSaveTimer = null;
let currentSessionId = null;

function initNotes(sessionId) {
  currentSessionId = sessionId;
  const area = document.getElementById('notesArea');
  const hint = document.getElementById('notesSaved');
  if (!area) return;
  // Load saved notes from storage
  chrome.storage.local.get([`notes_${sessionId}`]).then(d => {
    area.value = d[`notes_${sessionId}`] || '';
  });
  area.oninput = () => {
    if (hint) hint.textContent = '';
    clearTimeout(notesSaveTimer);
    notesSaveTimer = setTimeout(() => saveNotes(sessionId), 1500);
  };
}

async function saveNotes(sessionId) {
  const area = document.getElementById('notesArea');
  const hint = document.getElementById('notesSaved');
  if (!area) return;
  const notes = area.value.trim();
  // Cache locally
  await chrome.storage.local.set({ [`notes_${sessionId}`]: notes });
  // Send to backend so pipeline can read them
  const { authToken } = await chrome.storage.local.get(['authToken']);
  if (!authToken) return;
  try {
    await fetch(`${BACKEND}/api/sessions/${sessionId}/notes`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${authToken}` },
      body: JSON.stringify({ notes })
    });
    if (hint) { hint.textContent = 'saved'; setTimeout(() => { if (hint) hint.textContent = ''; }, 2000); }
  } catch(_) {}
}

function startEventPoll() {
  clearInterval(pollEventsInt);
  pollEventsInt = setInterval(async () => {
    try {
      const r = await chrome.runtime.sendMessage({ type: 'GET_EVENTS_SINCE', payload: { since: lastEventTs } });
      if (r?.events?.length) {
        r.events.forEach(ev => {
          // Count stats for all meaningful events regardless of display
          if (FEED_EVENTS.has(ev.eventType)) {
            stats.events++;
            if (ev.eventType === 'TAB_SWITCHED') stats.switches++;
          }
        });
        lastEventTs = r.events[r.events.length - 1].timestamp;
      }
    } catch(_) {}
  }, 2000);
}

function startPoll(sessionId) {
  clearInterval(pollInt);
  pollInt = setInterval(async () => {
    try {
      const { authToken } = await chrome.storage.local.get(['authToken']);
      if (!authToken) return;
      const r = await fetch(`${BACKEND}/api/sessions/${sessionId}/focus`, { headers: { 'Authorization': `Bearer ${authToken}` } });
      if (r.ok) updateFocus(await r.json());
      await refreshActivity(sessionId, authToken);
    } catch(_) {}
  }, 5000);
}

function startStatsTimer() {
  clearInterval(statsInt);
  statsInt = setInterval(() => {
    document.getElementById('stEvt').textContent = stats.events;
    document.getElementById('stSwt').textContent = stats.switches;
    document.getElementById('stDis').textContent = stats.distractions;
    if (stats.start) {
      const ms = Date.now() - stats.start;
      const m = Math.floor(ms/60000), h = Math.floor(m/60);
      document.getElementById('stDur').textContent = h > 0 ? `${h}h ${m%60}m` : `${m}m`;
    }
  }, 1000);
}

// Add this helper function BEFORE updateFocus (put it right above updateFocus)
function showDistractionState(isDistracted) {
  const focusVal = document.getElementById('focusVal');
  const focusFill = document.getElementById('focusFill');
  
  if (isDistracted) {
    if (focusVal) focusVal.style.color = '#ef4444'; // Red
    if (focusFill) focusFill.classList.add('red');
    // Also show the distraction banner if you have one
    const banner = document.getElementById('distractBanner');
    if (banner) banner.classList.remove('hidden');
  } else {
    if (focusVal) focusVal.style.color = ''; // Reset
    if (focusFill) focusFill.classList.remove('red');
    const banner = document.getElementById('distractBanner');
    if (banner) banner.classList.add('hidden');
  }
}

// Replace the existing updateFocus function with this one
function updateFocus(data) {
  const s = data.focusScore ?? null;
  if (s === null) return;
  
  if (data.isDistracted) stickyDistracted = true;
  else if (s > 0.60) stickyDistracted = false;
  const isDistracted = stickyDistracted || data.isDistracted;
  const pct = Math.round(s * 100);
  
  const focusVal = document.getElementById('focusVal');
  if (focusVal) focusVal.textContent = `${pct}%`;
  
  const fill = document.getElementById('focusFill');
  if (fill) fill.style.width = `${pct}%`;
  
  // Show red when distracted
  showDistractionState(isDistracted);
  
  const intentEl = document.getElementById('focusIntent');
  if (intentEl) intentEl.textContent = data.intent || 'Analyzing...';
  
  if (isDistracted) showDistract(data);
  else {
    const banner = document.getElementById('distractBanner');
    if (banner) banner.classList.add('hidden');
  }
}
function showDistract(data) {
  document.getElementById('dbMsg').textContent = data.explanation || 'Get back to your task';
  document.getElementById('distractBanner').classList.remove('hidden');
}

// Adds a "session started" marker at the bottom of the feed (oldest position)
function addTaskStarted() {
  const feed = document.getElementById('feed');
  if (!feed) return;
  feed.innerHTML = '';
  const el = document.createElement('div');
  el.className = 'ev-started';
  const t = new Date().toLocaleTimeString('en-US',{hour12:false,hour:'2-digit',minute:'2-digit'});
  el.innerHTML = `<span class="ev-time">${t}</span><span class="ev-pill ev-pill-start">session started</span>`;
  feed.appendChild(el);
}

// Only shows an entry when the URL matches a known label — everything else is silently skipped
// ── Activity: which part of your task you are on ─────────────────────────────
// One line per change of activity (Writing, Shopping...), named by a small text model
// from the page title or app. Tap a line to correct it; Trackerr learns from that.
let clearedAt = 0, correcting = false;

async function refreshActivity(sessionId, authToken) {
  if (correcting) return;
  const r = await fetch(`${BACKEND}/api/activity/session/${sessionId}`, { headers: { 'Authorization': `Bearer ${authToken}` } });
  if (!r.ok) return;
  const { timeline, activities } = await r.json();
  renderActivity((timeline || []).filter(x => x.end > clearedAt), activities || [], authToken);
}

function renderActivity(items, activities, authToken) {
  const feed = document.getElementById('feed');
  if (!items.length) { feed.innerHTML = '<div class="feed-empty">Tracking your activity...</div>'; return; }
  const hm = ms => new Date(ms).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  feed.replaceChildren(...items.slice().reverse().slice(0, MAX).map((x, i) => {
    const now = i === 0;
    const el = document.createElement('div');
    el.className = 'ev-simple' + (x.unsure ? ' ev-unsure' : '');
    el.title = x.example ? `${x.example}\nTap to correct` : '';
    const t = document.createElement('span'); t.className = 'ev-time';
    t.textContent = now ? `${hm(x.start)} – now` : `${hm(x.start)} – ${hm(x.end)}`;
    const pill = document.createElement('span'); pill.className = 'ev-pill'; pill.textContent = x.activity;
    const note = document.createElement('span'); note.className = 'ev-note';
    const mins = Math.round(x.minutes);
    note.textContent = x.unsure ? 'tap to name it'
      : now && x.pausedMinutes ? `paused ${x.pausedMinutes} min`
      : mins >= 1 ? `${mins} min` : '';
    el.append(t, pill, note);
    if (!['Outside Chrome', 'Away'].includes(x.activity) && x.example) el.onclick = () => startCorrect(el, x, activities, authToken);
    return el;
  }));
}

function startCorrect(el, item, activities, authToken) {
  if (correcting) return;
  correcting = true;
  const sel = document.createElement('select');
  sel.className = 'ev-correct';
  for (const name of [...activities.filter(a => a !== item.activity || item.unsure), 'Something else...']) {
    const o = document.createElement('option'); o.textContent = name; sel.append(o);
  }
  sel.prepend(new Option(item.unsure ? 'What were you doing?' : `Not ${item.activity}? I was...`, '', true, true));
  const done = () => { correcting = false; sel.remove(); };
  sel.onchange = async () => {
    let activity = sel.value;
    if (activity === 'Something else...') activity = (prompt('What were you doing?') || '').trim();
    if (!activity) return done();
    try {
      await fetch(`${BACKEND}/api/activity/correct`, {
        method: 'POST', headers: { 'Authorization': `Bearer ${authToken}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ example: item.example, activity }),
      });
      el.querySelector('.ev-pill').textContent = activity;
    } catch (_) {}
    done();
  };
  sel.onblur = done;
  el.after(sel);
  sel.focus();
}

// React to session changes elsewhere (dashboard, popup) so the UI never goes stale
chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== 'local') return;

  // ── Custom labels updated from Preferences ────────────────────────────────

  // ── Distraction cleared (user clicked "Go Back to Task") ──────────────────
  if ('distractionCleared' in changes) {
    stickyDistracted = false;
    const banner = document.getElementById('distractBanner');
    if (banner) banner.classList.add('hidden');
  }

  // ── Session ended ──────────────────────────────────────────────────────────
  if ('sessionActive' in changes && changes.sessionActive.newValue === false) {
    clearInterval(pollInt); clearInterval(statsInt); clearInterval(pollEventsInt);
    lastEventTs = 0;
    const feed = document.getElementById('feed');
    if (feed) feed.innerHTML = '<div class="feed-empty">Tracking your activity...</div>';
    const taskIn = document.getElementById('taskIn');     if (taskIn) taskIn.value = '';
    const descIn = document.getElementById('taskDescIn'); if (descIn) descIn.value = '';
    const sbTxt  = document.getElementById('sbTxt');      if (sbTxt) sbTxt.textContent = 'Start Tracking';
    const startBtn = document.getElementById('btnStart'); if (startBtn) startBtn.disabled = false;
    stats = { events:0, switches:0, distractions:0, start:null };
    showView('start');
    return;
  }

  // ── New session started or sessionId changed (e.g. from dashboard) ─────────
  const newSession = 'sessionId' in changes && changes.sessionId.newValue;
  const sessionBecameActive = 'sessionActive' in changes && changes.sessionActive.newValue === true;
  if (newSession || sessionBecameActive) {
    // Always reset distraction state at the start of a session
    stickyDistracted = false;
    document.getElementById('distractBanner')?.classList.add('hidden');
    chrome.storage.local.get(['authToken','sessionId','sessionActive','currentTask','taskDescription','sessionStartTime']).then(async d => {
      if (!d.sessionActive || !d.sessionId) return;
      clearInterval(pollEventsInt); clearInterval(pollInt); clearInterval(statsInt);
      // Show whatever we have in storage immediately
      document.getElementById('tName').textContent = d.currentTask || '—';
      document.getElementById('tDesc').textContent = d.taskDescription || '';
      stats = { events:0, switches:0, distractions:0, start: d.sessionStartTime || Date.now() };
      lastEventTs = 0;
      showView('active');
      startEventPoll();
      startPoll(d.sessionId);
      startStatsTimer();
      initNotes(d.sessionId);
      // Then fetch the authoritative task name from the backend
      if (d.authToken) {
        try {
          const r = await fetch(`${BACKEND}/api/sessions/${d.sessionId}`, {
            headers: { 'Authorization': `Bearer ${d.authToken}` }
          });
          if (r.ok) {
            const session = await r.json();
            if (session.task) {
              document.getElementById('tName').textContent = session.task;
              document.getElementById('tDesc').textContent = session.description || '';
            }
          }
        } catch(_) {}
      }
    });
  }
  // Add inside chrome.storage.onChanged.addListener, after the existing code
if (changes.sessionActive && changes.sessionActive.newValue === true) {
  // Session just started - show the task name
  setTimeout(async () => {
    const { currentTask } = await chrome.storage.local.get(['currentTask']);
    if (currentTask) {
      const taskElement = document.getElementById('task-started-message');
      if (taskElement) {
        taskElement.textContent = `task "${currentTask}" started`;
        taskElement.style.display = 'block';
        setTimeout(() => {
          if (taskElement) taskElement.style.display = 'none';
        }, 5000);
      }
    }
  }, 500); // Small delay to ensure UI is ready
}
});

async function init() {
  const d = await chrome.storage.local.get(['authToken','sessionId','sessionActive','currentTask','taskDescription','sessionStartTime']);
  if (d.sessionActive && d.sessionId) {
    // Show cached task name immediately so there's no blank flash
    document.getElementById('tName').textContent = d.currentTask || '—';
    document.getElementById('tDesc').textContent = d.taskDescription || '';
    stats.start = d.sessionStartTime || Date.now();
    lastEventTs = 0; // fetch all buffered events from this session
    showView('active');
    startEventPoll();
    startPoll(d.sessionId);
    startStatsTimer();
    initNotes(d.sessionId);
    // Then immediately fetch the authoritative session data from the backend
    // so we always show the real task name, not a stale one from chrome.storage
    if (d.authToken) {
      try {
        const r = await fetch(`${BACKEND}/api/sessions/${d.sessionId}`, {
          headers: { 'Authorization': `Bearer ${d.authToken}` }
        });
        if (r.ok) {
          const session = await r.json();
          if (session.task) {
            document.getElementById('tName').textContent = session.task;
            document.getElementById('tDesc').textContent = session.description || '';
            await chrome.storage.local.set({ currentTask: session.task, taskDescription: session.description || '' });
          }
        }
      } catch(_) {}
    }
  } else {
    showView('start');
  }
  
}
init();
