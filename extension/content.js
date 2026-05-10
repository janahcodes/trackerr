// content.js — Trackerr page event collector
(function(){
  if(window.__trackerrInjected) return;
  window.__trackerrInjected = true;
  const SCROLL_T=2000, CURSOR_T=5000, TYPE_T=1500;
  let lastScroll=0,lastCursor=0,typingTimer=null,typingStart=null,keyCount=0;
  let scrollMax=0,visStart=Date.now(),cPos={x:0,y:0},cTotal=0,mediaMap=new WeakMap();

  function send(type, data={}) {
    chrome.runtime.sendMessage({type:'CONTENT_EVENT',payload:{eventType:type,data:{...data,pageUrl:location.href,pageTitle:document.title}}}).catch(()=>{});
  }

  document.addEventListener('visibilitychange',()=>{
    if(document.visibilityState==='hidden') send('PAGE_HIDDEN',{visibleDurationMs:Date.now()-visStart});
    else { visStart=Date.now(); send('PAGE_VISIBLE',{}); }
  });

  document.addEventListener('keydown',(e)=>{
    if(!typingStart){ typingStart=Date.now(); send('TYPING_STARTED',{targetTag:e.target?.tagName}); }
    keyCount++;
    if(e.ctrlKey||e.metaKey) send('KEYBOARD_SHORTCUT',{shortcut:`${e.ctrlKey?'Ctrl':'Cmd'}+${e.key.toUpperCase()}`});
    clearTimeout(typingTimer);
    typingTimer=setTimeout(()=>{
      if(typingStart){ send('TYPING_STOPPED',{durationMs:Date.now()-typingStart,keystrokeCount:keyCount,wpm:Math.round((keyCount/5)/((Date.now()-typingStart)/60000))||0}); typingStart=null; keyCount=0; }
    },TYPE_T);
  },{capture:true,passive:true});

  document.addEventListener('input',(e)=>{
    const t=e.target; if(!t) return;
    send('INPUT_CHANGED',{targetTag:t.tagName,targetType:t.type||'',inputName:t.name||t.id||'',valueLength:(t.value||'').length});
  },{capture:true,passive:true});

  document.addEventListener('focus',(e)=>{
    const t=e.target; if(!t||!['INPUT','TEXTAREA','SELECT'].includes(t.tagName)&&!t.isContentEditable) return;
    send('INPUT_FOCUSED',{targetTag:t.tagName,inputName:t.name||t.id||''});
  },{capture:true,passive:true});

  document.addEventListener('submit',(e)=>{
    send('FORM_SUBMITTED',{formAction:e.target?.action||'',inputCount:e.target?.querySelectorAll('input,textarea').length||0});
  },{capture:true,passive:true});

  window.addEventListener('scroll',()=>{
    const now=Date.now(), h=document.documentElement, max=h.scrollHeight-h.clientHeight;
    const pct=max>0?Math.round(h.scrollTop/max*100):0;
    if(pct>scrollMax) scrollMax=pct;
    if(now-lastScroll<SCROLL_T) return; lastScroll=now;
    const dir=window.scrollY>(window._sy||0)?'down':'up'; window._sy=window.scrollY;
    send('SCROLL_EVENT',{scrollPercent:pct,scrollDepthMax:scrollMax,direction:dir});
  },{passive:true});

  document.addEventListener('click',(e)=>{
    const tag=e.target?.tagName?.toLowerCase()||'';
    const link=tag==='a'||e.target?.closest('a');
    send('CLICK',{tag,isLink:!!link,linkHref:link?(e.target?.href||e.target?.closest('a')?.href||'').substring(0,200):''});
  },{capture:true,passive:true});

  document.addEventListener('mousemove',(e)=>{
    const now=Date.now(); const dx=e.clientX-cPos.x,dy=e.clientY-cPos.y;
    cTotal+=Math.sqrt(dx*dx+dy*dy); cPos={x:e.clientX,y:e.clientY};
    if(now-lastCursor<CURSOR_T) return; lastCursor=now;
    send('CURSOR_ACTIVITY',{totalMovementPx:Math.round(cTotal)}); cTotal=0;
  },{passive:true});

  document.addEventListener('copy',(e)=>{
    const s=window.getSelection()?.toString()||'';
    send('TEXT_COPIED',{textLength:s.length,preview:s.substring(0,100)});
  },{capture:true,passive:true});

  document.addEventListener('paste',(e)=>{
    send('TEXT_PASTED',{textLength:(e.clipboardData?.getData('text')||'').length});
  },{capture:true,passive:true});

  document.addEventListener('selectionchange',debounce(()=>{
    const s=window.getSelection(); if(!s||s.isCollapsed) return;
    const t=s.toString().trim(); if(t.length>20) send('TEXT_SELECTED',{textLength:t.length});
  },500));

  function attachMedia(el){
    if(mediaMap.has(el)) return; mediaMap.set(el,true); const tag=el.tagName.toLowerCase();
    el.addEventListener('play',()=>send('MEDIA_PLAY',{mediaType:tag,duration:el.duration||0,title:document.title}));
    el.addEventListener('pause',()=>send('MEDIA_PAUSE',{mediaType:tag,currentTime:el.currentTime}));
    el.addEventListener('ended',()=>send('MEDIA_ENDED',{mediaType:tag,duration:el.duration||0}));
  }
  function scanMedia(){ document.querySelectorAll('video,audio').forEach(attachMedia); }
  function startMediaObserver(){
    if(!document.body){ document.addEventListener('DOMContentLoaded', startMediaObserver, {once:true}); return; }
    scanMedia(); new MutationObserver(scanMedia).observe(document.body,{childList:true,subtree:true});
  }
  startMediaObserver();

  const oP=history.pushState.bind(history), oR=history.replaceState.bind(history);
  history.pushState=(...a)=>{oP(...a);send('SPA_NAVIGATION',{url:location.href});};
  history.replaceState=(...a)=>{oR(...a);send('SPA_NAVIGATION',{url:location.href});};
  window.addEventListener('popstate',()=>send('SPA_NAVIGATION',{url:location.href}));
  window.addEventListener('beforeunload',()=>send('PAGE_UNLOAD',{timeOnPageMs:Date.now()-visStart,scrollDepthMax:scrollMax}));

  function debounce(fn,d){let t; return(...a)=>{clearTimeout(t);t=setTimeout(()=>fn(...a),d);};}

  send('PAGE_LOADED_CONTENT',{url:location.href,title:document.title,referrer:document.referrer});

  // ── Distraction overlay ───────────────────────────────────────────────────
  function _injectStyles(id, css) {
    if (document.getElementById(id)) return;
    const s = document.createElement('style');
    s.id = id; s.textContent = css;
    (document.head || document.documentElement).appendChild(s);
  }

  function showDistractionOverlay(explanation, isReminder) {
    removeDistractionOverlay();
    _injectStyles('trackerr-overlay-css', `
      #trackerr-overlay{position:fixed;inset:0;background:rgba(10,10,20,.93);z-index:2147483647;
        display:flex;align-items:center;justify-content:center;
        font-family:'Space Mono',monospace,sans-serif;backdrop-filter:blur(6px);}
      #trackerr-overlay-box{background:#0d0d1a;border:1px solid #ff3366;border-radius:14px;
        padding:36px 44px;max-width:440px;width:92%;text-align:center;
        box-shadow:0 0 60px rgba(255,51,102,.25);}
      #trackerr-overlay-icon{font-size:44px;margin-bottom:14px;}
      #trackerr-overlay-title{color:#ff3366;font-size:17px;font-weight:700;
        margin:0 0 10px;letter-spacing:1.5px;text-transform:uppercase;}
      #trackerr-overlay-msg{color:#8888aa;font-size:13px;margin:0 0 28px;line-height:1.6;}
      #trackerr-overlay-btns{display:flex;flex-direction:column;gap:10px;}
      #trackerr-btn-back{background:#10b981;color:#fff;border:none;border-radius:8px;
        padding:13px 22px;font-size:14px;font-weight:700;cursor:pointer;
        font-family:inherit;letter-spacing:.5px;transition:background .15s;}
      #trackerr-btn-back:hover{background:#059669;}
      #trackerr-btn-snooze{background:transparent;color:#8888aa;border:1px solid #2a2a40;
        border-radius:8px;padding:11px 22px;font-size:13px;cursor:pointer;
        font-family:inherit;transition:color .15s,border-color .15s;}
      #trackerr-btn-snooze:hover{color:#aaaacc;border-color:#44445a;}
    `);
    const box = document.createElement('div');
    box.id = 'trackerr-overlay';
    box.innerHTML = `
      <div id="trackerr-overlay-box">
        <div id="trackerr-overlay-icon">${isReminder ? '⏰' : '⚠️'}</div>
        <h2 id="trackerr-overlay-title">${isReminder ? 'Snooze Over — Back to Work' : 'Distraction Detected'}</h2>
        <p id="trackerr-overlay-msg">${explanation || (isReminder ? 'Your 5-minute break is up.' : 'You seem to be off task.')}</p>
        <div id="trackerr-overlay-btns">
          <button id="trackerr-btn-back">↩ Go Back to Task</button>
          ${!isReminder ? '<button id="trackerr-btn-snooze">⏱ Remind me in 5 min</button>' : ''}
        </div>
      </div>`;
    document.body.appendChild(box);

    document.getElementById('trackerr-btn-back').addEventListener('click', () => {
      removeDistractionOverlay(); removeSnoozePill();
      chrome.runtime.sendMessage({ type: 'GO_BACK_TO_TASK' }).catch(()=>{});
    });
    const snoozeBtn = document.getElementById('trackerr-btn-snooze');
    if (snoozeBtn) {
      snoozeBtn.addEventListener('click', () => {
        removeDistractionOverlay();
        chrome.runtime.sendMessage({ type: 'REMIND_IN_5' }).then(resp => {
          if (resp?.snoozeUntil) showSnoozePill(resp.snoozeUntil);
        }).catch(()=>{});
      });
    }
  }

  function removeDistractionOverlay() {
    document.getElementById('trackerr-overlay')?.remove();
    document.getElementById('trackerr-overlay-css')?.remove();
  }

  // ── Snooze countdown pill (draggable) ────────────────────────────────────
  function showSnoozePill(snoozeUntil) {
    removeSnoozePill();
    _injectStyles('trackerr-pill-css', `
      #trackerr-pill{position:fixed;bottom:22px;right:22px;z-index:2147483646;
        background:#0d0d1a;border:1px solid #f59e0b;border-radius:10px;
        padding:11px 18px;display:flex;align-items:center;gap:12px;
        font-family:'Space Mono',monospace,sans-serif;font-size:12px;color:#f59e0b;
        box-shadow:0 4px 24px rgba(245,158,11,.2);pointer-events:all;
        cursor:grab;user-select:none;}
      #trackerr-pill.dragging{cursor:grabbing;}
      #trackerr-pill-time{font-weight:700;min-width:38px;}
      #trackerr-pill-btn{background:transparent;border:none;color:#10b981;
        cursor:pointer;font-size:11px;font-family:inherit;
        text-decoration:underline;padding:0;white-space:nowrap;}
    `);
    const pill = document.createElement('div');
    pill.id = 'trackerr-pill';
    pill.innerHTML = `<span>⏱ Back to task in</span><span id="trackerr-pill-time">5:00</span><button id="trackerr-pill-btn">Go now</button>`;
    document.body.appendChild(pill);

    document.getElementById('trackerr-pill-btn').addEventListener('click', (e) => {
      e.stopPropagation();
      removeSnoozePill();
      chrome.runtime.sendMessage({ type: 'GO_BACK_TO_TASK' }).catch(()=>{});
    });

    // ── Drag logic ───────────────────────────────────────────────────────────
    let isDragging = false, dragOX = 0, dragOY = 0;
    pill.addEventListener('mousedown', (e) => {
      if (e.target.id === 'trackerr-pill-btn') return;
      isDragging = true;
      const rect = pill.getBoundingClientRect();
      dragOX = e.clientX - rect.left;
      dragOY = e.clientY - rect.top;
      pill.classList.add('dragging');
      e.preventDefault();
    });
    const onMove = (e) => {
      if (!isDragging) return;
      const x = e.clientX - dragOX, y = e.clientY - dragOY;
      pill.style.left = x + 'px'; pill.style.top = y + 'px';
      pill.style.right = 'auto'; pill.style.bottom = 'auto';
    };
    const onUp = () => { isDragging = false; pill.classList.remove('dragging'); };
    document.addEventListener('mousemove', onMove);
    document.addEventListener('mouseup', onUp);

    const tick = setInterval(() => {
      const rem = snoozeUntil - Date.now();
      const el = document.getElementById('trackerr-pill-time');
      if (!el || rem <= 0) {
        clearInterval(tick);
        document.removeEventListener('mousemove', onMove);
        document.removeEventListener('mouseup', onUp);
        removeSnoozePill();
        return;
      }
      const m = Math.floor(rem / 60000), s = Math.floor((rem % 60000) / 1000);
      el.textContent = `${m}:${String(s).padStart(2,'0')}`;
    }, 1000);
  }

  function removeSnoozePill() {
    document.getElementById('trackerr-pill')?.remove();
    document.getElementById('trackerr-pill-css')?.remove();
  }

  // ── Message listener (distraction alerts from background) ─────────────────
  chrome.runtime.onMessage.addListener((msg) => {
    if (msg.type === 'DISTRACTION_ALERT') {
      showDistractionOverlay(msg.payload?.explanation, false);
    }
    if (msg.type === 'DISTRACTION_REMINDER') {
      showDistractionOverlay(null, true);
    }
    if (msg.type === 'SNOOZE_STARTED') {
      showSnoozePill(msg.snoozeUntil);
    }
    if (msg.type === 'DISMISS_OVERLAY') {
      removeDistractionOverlay();
    }
  });

  // On page load, check if a snooze is active and show the countdown pill
  chrome.storage.local.get(['snoozeUntil']).then(({ snoozeUntil }) => {
    if (snoozeUntil && snoozeUntil > Date.now()) showSnoozePill(snoozeUntil);
  }).catch(()=>{});

  // React when snooze starts/ends, or distraction is cleared, on any other tab
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== 'local') return;
    if ('snoozeUntil' in changes) {
      const v = changes.snoozeUntil.newValue;
      if (v && v > Date.now()) showSnoozePill(v);
      else removeSnoozePill();
    }
    if ('distractionCleared' in changes) {
      removeDistractionOverlay();
      // Relay to dashboard React app so it resets sticky distraction state
      window.postMessage({ source: 'TRACKERR_EXT', type: 'DISTRACTION_CLEARED' }, '*');
    }
  });

  // Dashboard bridge — relay events between the dashboard web-app and the background
  const DASHBOARD_ORIGINS = [
    'http://localhost:3000',
    'http://127.0.0.1:3000',
    'https://trackerr-six.vercel.app',
  ];
  if (DASHBOARD_ORIGINS.includes(location.origin) && window === window.top) {
    console.log('[trackerr-bridge] dashboard bridge active on', location.origin);
    // Sync auth from the dashboard's localStorage (Zustand persist) into the extension.
    const syncAuth = () => {
      try {
        const raw = localStorage.getItem('trackerr-auth');
        if (!raw) { console.log('[trackerr-bridge] no trackerr-auth in localStorage yet'); return; }
        const parsed = JSON.parse(raw);
        const token = parsed?.state?.token;
        const userId = parsed?.state?.user?.id;
        const username = parsed?.state?.user?.username;
        if (!token) { console.log('[trackerr-bridge] localStorage has no token'); return; }
        chrome.runtime.sendMessage({ type: 'SET_AUTH', payload: { token, userId, userName: username } })
          .then(r => console.log('[trackerr-bridge] SET_AUTH sent, bg responded:', r))
          .catch(e => console.warn('[trackerr-bridge] SET_AUTH failed:', e));
      } catch(e) { console.warn('[trackerr-bridge] syncAuth error:', e); }
    };
    syncAuth();
    // Retry quickly at first (React may not have hydrated localStorage yet at document_start),
    // then fall back to a slow keep-alive interval.
    let _authAttempts = 0;
    const _fastAuth = setInterval(() => {
      syncAuth();
      if (++_authAttempts >= 15) clearInterval(_fastAuth); // stop after ~30s
    }, 2000);
    setInterval(syncAuth, 30000);

    // Real-time push: background calls chrome.tabs.sendMessage → we relay to the page
    chrome.runtime.onMessage.addListener((msg) => {
      if (msg.type === 'NEW_EVENT') {
        window.postMessage({ source: 'TRACKERR_EXT', type: 'NEW_EVENT', event: msg.event }, '*');
      }
      if (msg.type === 'SESSION_ENDED') {
        window.postMessage({ source: 'TRACKERR_EXT', type: 'SESSION_ENDED' }, '*');
      }
    });

    // One-time history fetch so the feed is populated when the dashboard loads/refreshes mid-session
    chrome.runtime.sendMessage({ type: 'GET_EVENTS_SINCE', payload: { since: 0 } })
      .then(r => {
        if (r?.events?.length) {
          r.events.forEach(ev => window.postMessage({ source: 'TRACKERR_EXT', type: 'NEW_EVENT', event: ev }, '*'));
        }
      }).catch(() => {});

    // Polling fallback — every 2 s, pull any new events from background and forward to
    // the page. Covers the case where chrome.tabs.sendMessage from the background fails
    // silently (e.g. content script was orphaned by extension reload).
    let _dashLastTs = 0;
    setInterval(() => {
      chrome.runtime.sendMessage({ type: 'GET_EVENTS_SINCE', payload: { since: _dashLastTs } })
        .then(r => {
          if (r?.events?.length) {
            r.events.forEach(ev => {
              window.postMessage({ source: 'TRACKERR_EXT', type: 'NEW_EVENT', event: ev }, '*');
              if (ev.timestamp > _dashLastTs) _dashLastTs = ev.timestamp;
            });
          }
        }).catch(() => {});
    }, 2000);

    // Page → background relay (SET_SESSION, STOP_SESSION, GET_HISTORY from React)
    window.addEventListener('message', e => {
      if (e.source !== window || e.data?.source !== 'TRACKERR_DASH') return;
      const { type, payload } = e.data;
      if (type === 'GET_HISTORY') {
        chrome.runtime.sendMessage({ type: 'GET_EVENTS_SINCE', payload: { since: 0 } })
          .then(r => {
            if (r?.events?.length) {
              r.events.forEach(ev => window.postMessage({ source: 'TRACKERR_EXT', type: 'NEW_EVENT', event: ev }, '*'));
            }
          }).catch(() => {});
        return;
      }
      chrome.runtime.sendMessage({ type, payload }).catch(() => {});
    });
  }
})();
