// popup.js
const BACKEND = 'https://trackerr-backend-production.up.railway.app';
const DASH_URL = 'https://trackerr-six.vercel.app';
let timerInterval = null, pollInterval = null;

async function openSidePanel() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  await chrome.sidePanel.open({ windowId: tab.windowId });
  window.close();
}

document.getElementById('btnOpenDashboard').onclick = () => chrome.tabs.create({ url: DASH_URL });
document.getElementById('btnSidePanel0').onclick = openSidePanel;
document.getElementById('btnSidePanel1').onclick = openSidePanel;
document.getElementById('btnSidePanel2').onclick = openSidePanel;
document.getElementById('btnDash1').onclick = () => chrome.tabs.create({ url: DASH_URL });

document.getElementById('btnStart').onclick = async () => {
  const task = document.getElementById('taskInput').value.trim() || 'Focus session';
  const desc = document.getElementById('taskDesc').value.trim();
  const btn = document.getElementById('btnStart');
  btn.disabled = true; btn.textContent = 'Starting...';
  const resp = await chrome.runtime.sendMessage({ type: 'START_SESSION', payload: { task, description: desc } });
  if (resp?.ok) {
    await chrome.storage.local.set({ currentTask: task, sessionStartTime: Date.now() });
    showView('active');
    document.getElementById('activeTask').textContent = task;
    startTimer();
    startPoll(resp.sessionId);
  } else {
    btn.disabled = false; btn.textContent = 'Start Tracking';
  }
};

document.getElementById('btnStop').onclick = async () => {
  clearInterval(timerInterval); clearInterval(pollInterval);
  await chrome.runtime.sendMessage({ type: 'STOP_SESSION' });
  showView('idle');
  document.getElementById('statusDot').classList.remove('active');
};

function showView(name) {
  ['Login','Idle','Active'].forEach(v => document.getElementById(`view${v}`).classList.add('hidden'));
  document.getElementById(`view${name.charAt(0).toUpperCase()+name.slice(1)}`).classList.remove('hidden');
}

function startTimer() {
  clearInterval(timerInterval);
  const el = document.getElementById('sessionTime');
  chrome.storage.local.get(['sessionStartTime'], ({ sessionStartTime }) => {
    const start = sessionStartTime || Date.now();
    timerInterval = setInterval(() => {
      const e = Date.now() - start;
      const m = Math.floor(e/60000), s = Math.floor((e%60000)/1000);
      const h = Math.floor(m/60);
      el.textContent = h > 0 ? `${h}:${String(m%60).padStart(2,'0')}:${String(s).padStart(2,'0')}` : `${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`;
    }, 1000);
  });
}

function startPoll(sessionId) {
  clearInterval(pollInterval);
  pollInterval = setInterval(async () => {
    try {
      const { authToken } = await chrome.storage.local.get(['authToken']);
      if (!authToken) return;
      const res = await fetch(`${BACKEND}/api/sessions/${sessionId}/focus`, {
        headers: { 'Authorization': `Bearer ${authToken}` }
      });
      if (!res.ok) return;
      const data = await res.json();
      const score = data.focusScore;
      if (score != null) {
        const pct = Math.round(score * 100);
        document.getElementById('focusVal').textContent = `${pct}%`;
        const fill = document.getElementById('meterFill');
        fill.style.width = `${pct}%`;
        fill.classList.toggle('red', score < 0.4);
        const alert = document.getElementById('alertBox');
        if (data.isDistracted) {
          document.getElementById('alertMsg').textContent = data.explanation || 'You seem distracted — get back on task';
          alert.classList.remove('hidden');
        } else {
          alert.classList.add('hidden');
        }
      }
    } catch(_) {}
  }, 5000);
}

async function init() {
  const data = await chrome.storage.local.get(['authToken','userId','userName','sessionActive','sessionId','currentTask','sessionStartTime']);
  if (!data.authToken) { showView('login'); return; }
  document.getElementById('userName').textContent = data.userName || 'user';
  if (data.sessionActive && data.sessionId) {
    showView('active');
    document.getElementById('activeTask').textContent = data.currentTask || '—';
    document.getElementById('statusDot').classList.add('active');
    startTimer();
    startPoll(data.sessionId);
  } else {
    showView('idle');
  }
}

init();
