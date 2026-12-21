// background.js — Trackerr Service Worker
const BACKEND = 'http://localhost:8000';
const DASHBOARD_URL = 'http://localhost:3000';
// All origins that host the dashboard (used for tab queries and bridge detection)
const DASHBOARD_TAB_PATTERNS = [
  `${DASHBOARD_URL}/*`,
  'http://localhost:3000/*',
  'http://127.0.0.1:3000/*',
];
let sessionId = null, authToken = null, userId = null;
let sessionActive = false, eventQueue = [], recentEvents = [];
let lastActiveTab = null, tabTimestamps = {}, windowFocused = true, lastEventTime = Date.now();
const notifiedEvents = new Set();

// Distraction detection state
let lastDistractionState = false;
let lastWorkTabId = null;    // last task-looking tab (for "Go Back to Task")
let lastUserTabId = null;    // last non-dashboard tab (where to show the overlay)
let cachedBlockedSites = []; // user's "always distracting" sites, refreshed every sync
const DISTRACTION_DOMAINS_BG = ['youtube.com','twitter.com','x.com','reddit.com','instagram.com','tiktok.com','facebook.com','netflix.com','twitch.tv','discord.com','9gag.com'];

// Recently-stopped session — prevents syncSession from resurrecting it before the backend commits
let lastStoppedId = null, lastStoppedAt = 0;

// Per-site cooldown for instant distraction alerts (resets when service worker restarts)
const blockedSiteAlertedAt = new Map();

// ==============================================
// RESTORE STATE
// ==============================================

async function loadSession() {
  const d = await chrome.storage.local.get(['sessionId','userId','authToken','sessionActive','lastStoppedId','lastStoppedAt','cachedBlockedSites']);
  sessionId = d.sessionId||null; userId = d.userId||null;
  authToken = d.authToken||null; sessionActive = d.sessionActive||false;
  lastStoppedId = d.lastStoppedId||null; lastStoppedAt = d.lastStoppedAt||0;
  cachedBlockedSites = d.cachedBlockedSites||[];
}

async function syncPrefs() {
  if (!authToken) return;
  try {
    const r = await fetch(`${BACKEND}/api/preferences`, { headers: { 'Authorization': `Bearer ${authToken}` } });
    if (!r.ok) return;
    const prefs = await r.json();
    cachedBlockedSites = prefs?.blockedSites || [];
    await chrome.storage.local.set({ cachedBlockedSites });
  } catch(_) {}
}

const _ready = loadSession().then(() => {
  if (authToken) syncSession();
});

// ==============================================
// ALARMS SETUP
// ==============================================

chrome.runtime.onInstalled.addListener(() => { setupAlarms(); });
chrome.runtime.onStartup.addListener(() => { setupAlarms(); });

function setupAlarms() {
  chrome.alarms.create('flush',       { periodInMinutes: 0.05 });
  chrome.alarms.create('beat',        { periodInMinutes: 0.083 });
  chrome.alarms.create('idle',        { periodInMinutes: 0.5 });
  chrome.alarms.create('calendar',    { periodInMinutes: 1 });
  chrome.alarms.create('syncSession', { periodInMinutes: 0.25 });
  chrome.alarms.create('focusCheck',  { periodInMinutes: 0.25 });
}
setupAlarms();

// ==============================================
// ALARM LISTENER
// ==============================================

chrome.alarms.onAlarm.addListener(async (alarm) => {
  await _ready;
  if (alarm.name === 'flush')       await flush();
  if (alarm.name === 'beat')        await heartbeat();
  if (alarm.name === 'idle')        checkIdle();
  if (alarm.name === 'calendar')    await calendarCheck();
  if (alarm.name === 'syncSession') { await syncSession(); await syncPrefs(); }
  if (alarm.name === 'focusCheck')  await checkFocusState();
  if (alarm.name === 'snoozeEnd')   await onSnoozeEnd();
});

// ==============================================
// SYNC SESSION
// ==============================================

async function syncSession() {
  if (!authToken) return;
  try {
    const r = await fetch(`${BACKEND}/api/sessions/active`, { headers: { 'Authorization': `Bearer ${authToken}` } });
    if (!r.ok) return;
    const data = await r.json();
    if (data && data.sessionId) {
      if (data.sessionId === lastStoppedId && Date.now() - lastStoppedAt < 60_000) {
        console.log('[trackerr] backend still shows stopped session active — retrying stop');
        try { await fetch(`${BACKEND}/api/sessions/${data.sessionId}/stop`, { method: 'POST', headers: { 'Authorization': `Bearer ${authToken}` } }); } catch(_) {}
        return;
      }
      if (!sessionActive || sessionId !== data.sessionId) {
        sessionId = data.sessionId; sessionActive = true;
        await chrome.storage.local.set({ sessionId, sessionActive: true, sessionStartTime: Date.now(), currentTask: data.task || '' });
        chrome.action.setBadgeText({ text: '●' });
        chrome.action.setBadgeBackgroundColor({ color: '#10b981' });
        console.log('[trackerr] picked up active session', sessionId);
      }
    } else if (sessionActive) {
      stopHelper(); sessionActive = false; sessionId = null; recentEvents = [];
      await chrome.storage.local.set({ sessionId: null, sessionActive: false });
      chrome.action.setBadgeText({ text: '' });
      console.log('[trackerr] session ended (backend has none)');
    }
  } catch(_) {}
}

// ==============================================
// TAB EVENT LISTENERS
// ==============================================

chrome.tabs.onCreated.addListener(async (tab) => {
  await _ready; if (!sessionActive) return;
  tabTimestamps[tab.id] = { openedAt: Date.now(), url: tab.url||'' };
  q('TAB_CREATED', { tabId: tab.id, url: tab.url||'', title: tab.title||'' });
});

chrome.tabs.onRemoved.addListener(async (tabId) => {
  await _ready; if (!sessionActive) return;
  const m = tabTimestamps[tabId]||{};
  q('TAB_CLOSED', { tabId, url: m.url||'', timeOpenMs: m.openedAt ? Date.now()-m.openedAt : 0 });
  delete tabTimestamps[tabId];
});

// ==============================================
// TAB ACTIVATED LISTENER
// ==============================================

chrome.tabs.onActivated.addListener(async (info) => {
  await _ready; if (!sessionActive) return;
  const tab = await chrome.tabs.get(info.tabId).catch(()=>null);
  if (!tab) return;
  if (lastActiveTab && tabTimestamps[lastActiveTab]?.lastFocusedAt) {
    q('TAB_TIME_SPENT', { tabId: lastActiveTab, url: tabTimestamps[lastActiveTab].url||'', durationMs: Date.now()-tabTimestamps[lastActiveTab].lastFocusedAt });
  }
  lastActiveTab = info.tabId;
  if (!tabTimestamps[info.tabId]) tabTimestamps[info.tabId] = { openedAt: Date.now() };
  tabTimestamps[info.tabId].lastFocusedAt = Date.now();
  tabTimestamps[info.tabId].url = tab.url||'';
  q('TAB_SWITCHED', { tabId: info.tabId, url: tab.url||'', title: tab.title||'' });
  const tabUrl = tab.url || '';
  checkInstantDistraction(tabUrl, info.tabId);
  const isDistractDomain = DISTRACTION_DOMAINS_BG.some(d => tabUrl.includes(d));
  if (!isDistractDomain && !tabUrl.startsWith('chrome://') && !tabUrl.startsWith('chrome-extension://')) {
    lastWorkTabId = info.tabId;
  }
  const isDash = tabUrl.includes(DASHBOARD_URL);
  if (!tabUrl.startsWith('chrome://') && !tabUrl.startsWith('chrome-extension://') && !isDash) {
    lastUserTabId = info.tabId;
  }
});

// ==============================================
// TAB UPDATED LISTENER – also clear scrolling status when leaving special pages
// ==============================================

chrome.tabs.onUpdated.addListener(async (tabId, change, tab) => {
  await _ready; if (!sessionActive) return;
  if (change.url) {
    if (tabTimestamps[tabId]) tabTimestamps[tabId].url = change.url;
    q('URL_CHANGED', { tabId, url: change.url, title: tab.title||'' });
    const sq = searchQuery(change.url);
    if (sq) q('SEARCH_PERFORMED', { tabId, query: sq, engine: searchEngine(change.url), url: change.url });
  }
  if (change.status==='complete') q('PAGE_LOADED', { tabId, url: tab.url||'', title: tab.title||'' });
});

chrome.windows.onFocusChanged.addListener(async (wid) => {
  await _ready; if (!sessionActive) return;
  windowFocused = wid !== chrome.windows.WINDOW_ID_NONE;
  q(windowFocused ? 'WINDOW_FOCUSED' : 'WINDOW_BLURRED', { windowId: wid });
  if (windowFocused) stopHelper(); else startHelper();
});

// ==============================================
// MAC HELPER (native messaging): runs only while you are outside Chrome
// ==============================================
let helperPort = null;

function startHelper() {
  if (helperPort || !sessionActive) return;
  try {
    helperPort = chrome.runtime.connectNative('com.trackerr.helper');
  } catch (_) { helperPort = null; return; }
  helperPort.onMessage.addListener((msg) => {
    if (!sessionActive) return;
    if (msg.type === 'app') q('DESKTOP_ACTIVITY', { app: msg.app, idleSeconds: msg.idleSeconds, away: !!msg.away });
    else if (msg.type === 'label') q('AWAY_LABELED', { label: msg.label, awayMinutes: msg.awayMinutes });
    flush();
  });
  helperPort.onDisconnect.addListener(() => {
    if (chrome.runtime.lastError) console.log('[trackerr-helper] not available:', chrome.runtime.lastError.message);
    helperPort = null;
  });
}

function stopHelper() {
  if (!helperPort) return;
  try { helperPort.disconnect(); } catch (_) {}
  helperPort = null;
}

chrome.webNavigation.onCompleted.addListener(async (d) => {
  await _ready; if (!sessionActive || d.frameId!==0) return;
  q('NAVIGATION_COMPLETED', { tabId: d.tabId, url: d.url });
  checkInstantDistraction(d.url, d.tabId);
});

chrome.idle.onStateChanged.addListener(async (s) => {
  await _ready; if (sessionActive) q('IDLE_STATE_CHANGED', { state: s });
});

async function checkIdle() {
  if (!sessionActive) return;
  const t = Date.now()-lastEventTime;
  if (t > 60000) q('EXTENDED_INACTIVITY', { silentDurationMs: t });
}

async function heartbeat() {
  if (!sessionActive||!sessionId) return;
  const tabs = await chrome.tabs.query({ active:true, lastFocusedWindow:true });
  q('HEARTBEAT', { sessionId, activeUrl: tabs[0]?.url||'', windowFocused });
}

// ==============================================
// CALENDAR NOTIFICATIONS
// ==============================================

async function calendarCheck() {
  if (!authToken) { console.log('[trackerr-cal] skip — no authToken'); return; }
  try {
    const now = new Date();
    const res = await fetch(`${BACKEND}/api/calendar?year=${now.getFullYear()}&month=${now.getMonth()+1}`, {
      headers: { 'Authorization': `Bearer ${authToken}` }
    });
    if (!res.ok) { console.warn('[trackerr-cal] calendar fetch failed', res.status); return; }
    let events = await res.json() || [];
    try {
      const nm = (now.getMonth()+1) === 12 ? 1 : (now.getMonth()+2);
      const ny = (now.getMonth()+1) === 12 ? now.getFullYear()+1 : now.getFullYear();
      const r2 = await fetch(`${BACKEND}/api/calendar?year=${ny}&month=${nm}`, { headers: { 'Authorization': `Bearer ${authToken}` } });
      if (r2.ok) events = events.concat(await r2.json() || []);
    } catch(_) {}
    for (const ev of events) {
      if (ev.completed || notifiedEvents.has(ev.id)) continue;
      const start = new Date(ev.startDate);
      if (ev.reminderMinutes === null || ev.reminderMinutes === undefined) continue;
      const fireAt = start.getTime() - (ev.reminderMinutes * 60000);
      const diff = fireAt - now.getTime();
      if (diff <= 30000 && diff >= -60000) {
        notifiedEvents.add(ev.id);
        chrome.notifications.create(`cal_${ev.id}`, {
          type: 'basic', iconUrl: 'icons/icon48.png',
          title: `\uD83D\uDCC5 ${ev.title}`,
          message: (ev.description ? ev.description + ' · ' : '') + 'at ' + start.toLocaleTimeString('en-US',{hour:'2-digit',minute:'2-digit'}),
          priority: ['critical','high'].includes(ev.priority) ? 2 : 1,
          requireInteraction: ev.priority==='critical',
        });
        console.log('[trackerr-cal] firing notification for', ev.title);
      }
    }
  } catch(e) { console.warn('[trackerr-cal] check error', e); }
}

chrome.notifications.onClicked.addListener(async (id) => {
  if (id.startsWith('cal_')) {
    chrome.tabs.create({ url: `${DASHBOARD_URL}/calendar` });
    chrome.notifications.clear(id);
  }
  if (id.startsWith('trackerr_distract_')) {
    chrome.notifications.clear(id);
    lastDistractionState = false;
    if (lastWorkTabId) {
      try {
        const tab = await chrome.tabs.get(lastWorkTabId);
        await chrome.windows.update(tab.windowId, { focused: true });
        await chrome.tabs.update(lastWorkTabId, { active: true });
      } catch(_) {}
    }
  }
});

// ==============================================
// DISTRACTION DETECTION
// ==============================================

async function checkInstantDistraction(url, tabId) {
  if (!sessionActive || !url || !cachedBlockedSites.length) return;
  const matchedSite = cachedBlockedSites.find(site => url.includes(site));
  if (!matchedSite) return;
  const { snoozeUntil = 0 } = await chrome.storage.local.get('snoozeUntil');
  if (snoozeUntil > Date.now()) return;
  const lastAt = blockedSiteAlertedAt.get(matchedSite) || 0;
  if (Date.now() - lastAt < 30_000) return;
  blockedSiteAlertedAt.set(matchedSite, Date.now());
  lastDistractionState = true;
  await chrome.storage.local.set({ lastAlertAt: Date.now() });
  const msg = `You opened a blocked site: ${matchedSite}`;
  if (tabId) chrome.tabs.sendMessage(tabId, { type: 'DISTRACTION_ALERT', payload: { explanation: msg } }).catch(()=>{});
  chrome.notifications.create('trackerr_distract_' + Date.now(), {
    type: 'basic', iconUrl: 'icons/icon48.png',
    title: '🚫 Blocked Site',
    message: msg,
    buttons: [{ title: '↩ Go Back to Task' }, { title: '⏱ Remind me in 5 min' }],
    requireInteraction: true, priority: 2,
  });
}

async function checkFocusState() {
  if (!sessionActive || !sessionId || !authToken) return;
  const { snoozeUntil } = await chrome.storage.local.get('snoozeUntil');
  if (snoozeUntil && snoozeUntil > Date.now()) return;
  try {
    const r = await fetch(`${BACKEND}/api/sessions/${sessionId}/focus`, {
      headers: { 'Authorization': `Bearer ${authToken}` }
    });
    if (!r.ok) return;
    const data = await r.json();
    if (!data || data.focusScore === null || data.focusScore === undefined) return;

    const isDistracted = data.isDistracted === true;
    console.log(`[trackerr-focus] score=${(data.focusScore*100).toFixed(0)}% distracted=${isDistracted} intent=${data.intent}`);

    if (isDistracted && !lastDistractionState) {
      const { lastAlertAt = 0 } = await chrome.storage.local.get('lastAlertAt');
      if (Date.now() - lastAlertAt < 3 * 60 * 1000) {
        console.log('[trackerr-focus] distracted but in cooldown, skipping alert');
        lastDistractionState = true;
        return;
      }
      await chrome.storage.local.set({ lastAlertAt: Date.now() });
      lastDistractionState = true;
      console.log('[trackerr-focus] 🔴 DISTRACTION DETECTED — firing alert');

      const msg = data.explanation || 'You seem to be off task';
      const targetId = lastUserTabId || lastActiveTab;
      if (targetId) {
        chrome.tabs.sendMessage(targetId, { type: 'DISTRACTION_ALERT', payload: { explanation: msg } }).catch(()=>{});
      }

      const notifId = 'trackerr_distract_' + Date.now();
      chrome.notifications.create(notifId, {
        type: 'basic', iconUrl: 'icons/icon48.png',
        title: '⚠️ Distraction Detected',
        message: msg,
        buttons: [{ title: '↩ Go Back to Task' }, { title: '⏱ Remind me in 5 min' }],
        requireInteraction: true, priority: 2,
      });
    } else if (!isDistracted) {
      lastDistractionState = false;
    }
  } catch(_) {}
}

// ==============================================
// SNOOZE AND OVERLAY FUNCTIONS
// ==============================================

async function dismissOverlayOnAllTabs() {
  const tabs = await chrome.tabs.query({});
  for (const tab of tabs) {
    if (tab.id && tab.url && !tab.url.startsWith('chrome://') && !tab.url.startsWith('chrome-extension://')) {
      chrome.tabs.sendMessage(tab.id, { type: 'DISMISS_OVERLAY' }).catch(()=>{});
    }
  }
}

async function onSnoozeEnd() {
  await chrome.storage.local.remove('snoozeUntil');
  lastDistractionState = false;
  const tabs = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  for (const tab of tabs) {
    if (tab.id && tab.url && !tab.url.startsWith('chrome://') && !tab.url.startsWith('chrome-extension://')) {
      chrome.tabs.sendMessage(tab.id, { type: 'DISTRACTION_REMINDER' }).catch(()=>{});
    }
  }
}

chrome.notifications.onButtonClicked.addListener(async (notifId, btnIdx) => {
  if (!notifId.startsWith('trackerr_distract_')) return;
  chrome.notifications.clear(notifId);
  dismissOverlayOnAllTabs();
  if (btnIdx === 0) {
    lastDistractionState = false;
    chrome.storage.local.set({ distractionCleared: Date.now() });
    if (lastWorkTabId) {
      try {
        const tab = await chrome.tabs.get(lastWorkTabId);
        await chrome.windows.update(tab.windowId, { focused: true });
        await chrome.tabs.update(lastWorkTabId, { active: true });
      } catch(_) {}
    }
  } else if (btnIdx === 1) {
    const snoozeUntil = Date.now() + 5 * 60 * 1000;
    await chrome.storage.local.set({ snoozeUntil });
    chrome.alarms.create('snoozeEnd', { delayInMinutes: 5 });
    lastDistractionState = false;
    const tabs = await chrome.tabs.query({});
    for (const tab of tabs) {
      if (tab.id && tab.url && !tab.url.startsWith('chrome://')) {
        chrome.tabs.sendMessage(tab.id, { type: 'SNOOZE_STARTED', snoozeUntil }).catch(()=>{});
      }
    }
  }
});

// ==============================================
// MESSAGE HANDLER
// ==============================================

chrome.runtime.onMessage.addListener((msg, sender, respond) => {
  const { type, payload } = msg;
  if (type==='CONTENT_EVENT') {
    _ready.then(() => {
      if (sessionActive) { lastEventTime=Date.now(); q(payload.eventType, {...payload.data, tabId:sender.tab?.id, url:sender.tab?.url}); }
    });
    respond({ok:true}); return;
  }
  if (type==='START_SESSION') { _ready.then(() => startSession(payload).then(respond).catch(e => respond({ok:false,error:String(e)}))); return true; }
  if (type==='STOP_SESSION')  { _ready.then(() => stopSession().then(respond).catch(() => respond({ok:true}))); return true; }
  if (type==='SET_AUTH') {
    const isNew = authToken !== payload.token;
    authToken=payload.token; userId=payload.userId;
    chrome.storage.local.set({authToken:payload.token, userId:payload.userId, userName: payload.userName||''});
    if (isNew) syncSession();
    respond({ok:true}); return;
  }
  if (type==='GET_STATUS') { respond({sessionActive,sessionId,userId}); return; }
  if (type==='GET_EVENTS_SINCE') {
    const since = payload?.since ?? 0;
    respond({ events: recentEvents.filter(e => e.timestamp > since) });
    return;
  }
  if (type==='SET_SESSION') {
    sessionId = payload.sessionId; sessionActive = true;
    if (payload.authToken) authToken = payload.authToken;
    const storageData = {
      sessionId: payload.sessionId, sessionActive: true, sessionStartTime: Date.now(),
      ...(payload.task !== undefined ? { currentTask: payload.task, taskDescription: payload.description || '' } : {}),
      ...(payload.authToken ? { authToken: payload.authToken } : {}),
    };
    chrome.storage.local.set(storageData).then(() => respond({ ok: true }));
    return true;
  }
  if (type==='SET_TASK') {
    q('TASK_SET', {task:payload.task});
    chrome.storage.local.set({currentTask:payload.task,taskDescription:payload.description||''});
    respond({ok:true}); return;
  }
  if (type==='GO_BACK_TO_TASK') {
    lastDistractionState = false;
    chrome.storage.local.set({ distractionCleared: Date.now(), lastAlertAt: 0 });
    dismissOverlayOnAllTabs();
    _ready.then(async () => {
      if (lastWorkTabId) {
        try {
          const tab = await chrome.tabs.get(lastWorkTabId);
          await chrome.windows.update(tab.windowId, { focused: true });
          await chrome.tabs.update(lastWorkTabId, { active: true });
        } catch(_) {}
      }
      respond({ ok: true });
    });
    return true;
  }
  if (type==='SET_CUSTOM_LABELS') {
    chrome.storage.local.set({ customLabels: payload?.labels || {} });
    respond({ok:true}); return;
  }
  if (type==='REMIND_IN_5') {
    const snoozeUntil = Date.now() + 5 * 60 * 1000;
    chrome.storage.local.set({ snoozeUntil });
    chrome.alarms.create('snoozeEnd', { delayInMinutes: 5 });
    lastDistractionState = false;
    dismissOverlayOnAllTabs();
    respond({ ok: true, snoozeUntil });
    return true;
  }
  return true;
});

// ==============================================
// SESSION CONTROL FUNCTIONS
// ==============================================

async function startSession(payload) {
  try {
    const res = await fetch(`${BACKEND}/api/sessions/start`, {
      method:'POST',
      headers:{'Content-Type':'application/json','Authorization':`Bearer ${authToken}`},
      body: JSON.stringify({ task:payload.task||'', description:payload.description||'' })
    });
    const data = await res.json();
    sessionId = data.sessionId; sessionActive = true;
    await chrome.storage.local.set({sessionId,sessionActive:true,sessionStartTime:Date.now()});
    chrome.action.setBadgeText({text:'●'});
    chrome.action.setBadgeBackgroundColor({color:'#10b981'});
    return {ok:true, sessionId};
  } catch(e) {
    sessionId = `local_${Date.now()}`; sessionActive = true;
    await chrome.storage.local.set({sessionId,sessionActive:true,sessionStartTime:Date.now()});
    chrome.action.setBadgeText({text:'●'});
    chrome.action.setBadgeBackgroundColor({color:'#f59e0b'});
    return {ok:true, sessionId, offline:true};
  }
}

async function stopSession() {
  await flush();
  const stoppedId = sessionId;
  if (stoppedId) {
    for (let i = 0; i < 3; i++) {
      try {
        const r = await fetch(`${BACKEND}/api/sessions/${stoppedId}/stop`,{method:'POST',headers:{'Authorization':`Bearer ${authToken}`}});
        if (r.ok || r.status === 404) break;
      } catch(_) {}
      await new Promise(r => setTimeout(r, 400));
    }
  }
  stopHelper(); sessionActive=false; sessionId=null; recentEvents=[];
  if (stoppedId) { lastStoppedId = stoppedId; lastStoppedAt = Date.now(); }
  await chrome.storage.local.set({sessionId:null,sessionActive:false,lastStoppedId:lastStoppedId,lastStoppedAt:lastStoppedAt});
  chrome.action.setBadgeText({text:''});
  chrome.tabs.query({ url: DASHBOARD_TAB_PATTERNS }, tabs => {
    tabs.forEach(t => chrome.tabs.sendMessage(t.id, { type: 'SESSION_ENDED' }).catch(()=>{}));
  });
  return {ok:true};
}

function q(eventType, data={}) {
  if (!sessionActive) return;
  const event = {eventType,sessionId,userId,timestamp:Date.now(),data};
  eventQueue.push(event);
  recentEvents.push(event);
  if (recentEvents.length > 300) recentEvents.shift();
  console.log('[trackerr] event:', eventType, '— queue:', eventQueue.length);
  chrome.tabs.query({ url: DASHBOARD_TAB_PATTERNS }, tabs => {
    tabs.forEach(t => chrome.tabs.sendMessage(t.id, { type: 'NEW_EVENT', event }).catch(()=>{}));
  });
  if (eventQueue.length>=50) flush();
}

async function flush() {
  if (!eventQueue.length) return;
  if (!sessionId) {
    console.warn('[trackerr] flush skipped: no sessionId — auth?', !!authToken, '— queue:', eventQueue.length);
    if (authToken) await syncSession();
    if (!sessionId) return;
  }
  if (!authToken) {
    console.warn('[trackerr] flush skipped: no authToken — queue:', eventQueue.length);
    return;
  }
  const batch = eventQueue.splice(0).map(e => ({ ...e, sessionId: sessionId, userId: userId || e.userId }));
  try {
    const r = await fetch(`${BACKEND}/api/events/batch`,{
      method:'POST',
      headers:{'Content-Type':'application/json','Authorization':`Bearer ${authToken}`},
      body: JSON.stringify({events:batch})
    });
    if (!r.ok) {
      console.warn('[trackerr] flush failed', r.status, '— restoring batch');
      eventQueue.unshift(...batch.slice(-100));
    } else {
      console.log('[trackerr] flushed', batch.length, 'events');
    }
  } catch(e) {
    console.warn('[trackerr] flush error', e);
    eventQueue.unshift(...batch.slice(-100));
  }
}

function searchQuery(url) {
  try { const u=new URL(url); return u.searchParams.get('q')||u.searchParams.get('query')||null; } catch(_){return null;}
}

function searchEngine(url) {
  if(url.includes('google.com')) return 'google';
  if(url.includes('bing.com'))   return 'bing';
  if(url.includes('youtube.com'))return 'youtube';
  if(url.includes('duckduckgo.com'))return 'duckduckgo';
  return 'other';
}