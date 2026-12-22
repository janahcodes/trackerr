import { useEffect, useState } from 'react'
import { useSessionStore, useAuthStore, useAnalyticsStore, apiFetch } from '../store'
import s from './DashboardPage.module.css'

const COLORS = {
  URL_CHANGED:'#6366f1', TAB_SWITCHED:'#6366f1', TAB_CREATED:'#10b981', TAB_CLOSED:'#ef4444',
  SEARCH_PERFORMED:'#f59e0b', TYPING_STOPPED:'#8b5cf6', TYPING_STARTED:'#8b5cf6',
  CLICK:'#3b82f6', SCROLL_EVENT:'#06b6d4', MEDIA_PLAY:'#f97316', MEDIA_PAUSE:'#f97316',
  IDLE_STATE_CHANGED:'#ef4444', PAGE_LOADED:'#10b981', FORM_SUBMITTED:'#10b981',
  HEARTBEAT:'#374151', WINDOW_BLURRED:'#ef4444', DESKTOP_ACTIVITY:'#f59e0b', AWAY_LABELED:'#10b981', KEYBOARD_SHORTCUT:'#8b5cf6',
}

function detail(ev) {
  const d = ev.data || {}
  switch (ev.eventType) {
    case 'URL_CHANGED': return trunc(d.url||'', 80)
    case 'TAB_SWITCHED': return trunc(d.title||d.url||'', 70)
    case 'SEARCH_PERFORMED': return `[${d.engine||'?'}] ${d.query||''}`
    case 'TYPING_STOPPED': return `${d.keystrokeCount||0} keys · ${d.wpm||0} WPM`
    case 'SCROLL_EVENT': return `${d.scrollPercent||0}% · ${d.direction||''}`
    case 'CLICK': return d.isLink ? `→ ${trunc(d.linkHref||'',60)}` : `<${d.tag||'?'}>`
    case 'MEDIA_PLAY': return trunc(d.title||d.src||'', 60)
    case 'IDLE_STATE_CHANGED': return `state: ${d.state}`
    case 'EXTENDED_INACTIVITY': return `silent ${Math.round((d.silentDurationMs||0)/1000)}s`
    case 'FORM_SUBMITTED': return `${d.inputCount||0} fields`
    case 'KEYBOARD_SHORTCUT': return d.shortcut||''
    case 'TEXT_COPIED': return `${d.textLength||0} chars`
    case 'PAGE_LOADED': return trunc(d.title||d.url||'', 60)
    case 'DESKTOP_ACTIVITY': return d.away ? `away from the Mac (${Math.round((d.idleSeconds||0)/60)} min, ${d.app||'unknown app'})` : `outside Chrome: ${d.app||'unknown app'}`
    case 'AWAY_LABELED': return `you said: ${d.label||'?'} (${d.awayMinutes||'?'} min away)`
    case 'WINDOW_BLURRED': return 'left Chrome'
    case 'WINDOW_FOCUSED': return 'back in Chrome'
    default: return ''
  }
}
function trunc(str, n) { return str && str.length > n ? str.slice(0,n)+'…' : (str||'') }
function fmtTime(ts) {
  return new Date(ts||Date.now()).toLocaleTimeString('en-US',{hour12:false,hour:'2-digit',minute:'2-digit',second:'2-digit'})
}
function fmtDur(secs) {
  if (!secs) return '—'
  const m = Math.floor(secs/60)
  return Math.floor(m/60) > 0 ? `${Math.floor(m/60)}h ${m%60}m` : `${m}m`
}

function StatCard({ label, value, hint, accent }) {
  return (
    <div style={{background:'var(--bg2)',border:'1px solid var(--border)',borderRadius:'var(--radius-lg)',padding:'16px 18px',display:'flex',flexDirection:'column',gap:6}}>
      <span style={{fontSize:10,fontWeight:600,letterSpacing:.6,color:'var(--text3)'}}>{label}</span>
      <span style={{fontSize:26,fontWeight:800,letterSpacing:-.5,color: accent || 'var(--text)'}}>{value}</span>
      {hint && <span style={{fontSize:11,color:'var(--text3)'}}>{hint}</span>}
    </div>
  )
}

function relTime(iso) {
  if (!iso) return ''
  const ms = Date.now() - new Date(iso).getTime()
  if (ms < 60_000) return 'just now'
  const m = Math.floor(ms / 60_000)
  if (m < 60) return `${m}m ago`
  const h = Math.floor(m / 60)
  if (h < 24) return `${h}h ago`
  const d = Math.floor(h / 24)
  if (d < 7) return `${d}d ago`
  return new Date(iso).toLocaleDateString()
}

function Timer({ startedAt }) {
  const [elapsed, setElapsed] = useState(0)
  useEffect(() => {
    const start = startedAt ? new Date(startedAt).getTime() : Date.now()
    const iv = setInterval(() => setElapsed(Date.now()-start), 1000)
    return () => clearInterval(iv)
  }, [startedAt])
  const m = Math.floor(elapsed/60000), sec = Math.floor((elapsed%60000)/1000), h = Math.floor(m/60)
  return <span className={s.timer}>{h>0?`${h}:${String(m%60).padStart(2,'0')}:${String(sec).padStart(2,'0')}`:`${String(m).padStart(2,'0')}:${String(sec).padStart(2,'0')}`}</span>
}

const FILTERS = ['all','nav','input','media','idle']

// Your labels teach your own model. Until it beats the starter rules, the starter rules decide.
function LabelButtons({sessionId}){
  const [status,setStatus]=useState(null)
  const [sent,setSent]=useState('')
  const load=()=>apiFetch('/training/status').then(setStatus).catch(()=>{})
  useEffect(()=>{load()},[])
  const label=async distracted=>{
    try{
      await apiFetch('/training/feedback',{method:'POST',body:JSON.stringify({sessionId,distracted})})
      setSent(distracted?'Saved: distracted':'Saved: focused')
      setTimeout(()=>{setSent('');load()},2500)
    }catch(_){setSent('Could not save, try again in a moment')}
  }
  const n=status?.labels||0, need=status?.needed||30
  const line=!status?null:status.active
    ? `Using your own model (${Math.round(status.modelAccuracy*100)}% vs ${Math.round(status.starterAccuracy*100)}% for the starter rules), ${n} labels`
    : n<need ? `Learning from you: ${n} of ${need} labels. Starter rules until then.`
    : `Your model is training on ${n} labels; the starter rules are still more accurate${status.modelAccuracy!=null?` (${Math.round(status.starterAccuracy*100)}% vs ${Math.round(status.modelAccuracy*100)}%)`:''}.`
  return(
    <div style={{marginTop:10}}>
      <div style={{display:'flex',gap:8,alignItems:'center',flexWrap:'wrap'}}>
        <span className={s.muted}>Right now I was:</span>
        <button className={s.intentBadge} style={{cursor:'pointer'}} onClick={()=>label(false)}>Focused</button>
        <button className={`${s.intentBadge} ${s.badgeRed}`} style={{cursor:'pointer'}} onClick={()=>label(true)}>Distracted</button>
        {sent&&<span className={s.muted}>{sent}</span>}
      </div>
      {line&&<p className={s.muted} style={{marginTop:6}}>{line}</p>}
    </div>
  )
}

export default function DashboardPage() {
  const { activeSession, sessions, focusState, liveEvents, startSession, stopSession, fetchSessions, fetchActiveSession, fetchFocusState, pushLiveEvent, clearLiveEvents, clearDistraction } = useSessionStore()
  const { overview, fetchAll: fetchAnalytics } = useAnalyticsStore()
  const [task, setTask] = useState('')
  const [taskDesc, setTaskDesc] = useState('')
  const [starting, setStarting] = useState(false)
  const [startError, setStartError] = useState('')
  const [filter, setFilter] = useState('all')
  const [showStartForm, setShowStartForm] = useState(false)
  const [goals, setGoals] = useState([])
  const [goalInput, setGoalInput] = useState('')
  const [confirmingGoalId, setConfirmingGoalId] = useState(null)
  const [milestones, setMilestones] = useState([])
  const [milestoneInput, setMilestoneInput] = useState('')

  // Persist goals across refreshes
  useEffect(() => {
    try {
      const saved = JSON.parse(localStorage.getItem('trackerr-goals') || '[]')
      if (Array.isArray(saved) && saved.length > 0) setGoals(saved)
    } catch {}
  }, [])
  useEffect(() => {
    try { localStorage.setItem('trackerr-goals', JSON.stringify(goals)) } catch {}
  }, [goals])

  // Persist milestones across refreshes
  useEffect(() => {
    try {
      const saved = JSON.parse(localStorage.getItem('trackerr-milestones') || '[]')
      if (Array.isArray(saved) && saved.length > 0) setMilestones(saved)
    } catch {}
  }, [])
  useEffect(() => {
    try { localStorage.setItem('trackerr-milestones', JSON.stringify(milestones)) } catch {}
  }, [milestones])

  const addGoal = () => {
    const text = goalInput.trim()
    if (!text) return
    setGoals(g => [...g, { id: Date.now(), text }])
    setGoalInput('')
  }
  const removeGoal = (id) => { setGoals(g => g.filter(x => x.id !== id)); setConfirmingGoalId(null) }
  const confirmGoal = (id) => setConfirmingGoalId(id)

  const addMilestone = () => {
    const text = milestoneInput.trim()
    if (!text) return
    setMilestones(m => [...m, { id: Date.now(), text }])
    setMilestoneInput('')
  }
  const removeMilestone = (id) => setMilestones(m => m.filter(x => x.id !== id))

  // Load active session on mount and keep it in sync
  useEffect(() => {
    fetchActiveSession()
    fetchSessions(20)
    fetchAnalytics(7)
    const iv = setInterval(() => {
      fetchActiveSession()
      fetchFocusState()
    }, 10000)
    return () => clearInterval(iv)
  }, [])

  // When the session ends, refresh the dashboard stats so the between-sessions view is current
  useEffect(() => {
    if (!activeSession) { fetchSessions(20); fetchAnalytics(7) }
  }, [activeSession?.sessionId])

  // Poll focus state more frequently when session is active; also request event history
  useEffect(() => {
    if (!activeSession) return
    fetchFocusState()
    const iv = setInterval(fetchFocusState, 5000)
    // Ask the extension bridge to replay buffered events from this session
    window.postMessage({ source: 'TRACKERR_DASH', type: 'GET_HISTORY', payload: {} }, '*')
    return () => clearInterval(iv)
  }, [activeSession?.sessionId])

  // Receive events / lifecycle messages relayed by the content-script bridge
  useEffect(() => {
    const handler = (e) => {
      if (e.data?.source !== 'TRACKERR_EXT') return
      if (e.data.type === 'NEW_EVENT') {
        // HEARTBEAT is just a keep-alive ping — still tracked & flushed in the background, just not displayed
        if (e.data.event?.eventType === 'HEARTBEAT') return
        pushLiveEvent(e.data.event)
      }
      if (e.data.type === 'DISTRACTION_CLEARED') {
        clearDistraction()
      }
      if (e.data.type === 'SESSION_ENDED') {
        useSessionStore.setState({ activeSession: null, focusState: null, liveEvents: [] })
        setShowStartForm(false)
        setTask('')
        setTaskDesc('')
        setGoals([])
        setConfirmingGoalId(null)
        try { localStorage.removeItem('trackerr-goals') } catch {}
        setMilestones([])
        setMilestoneInput('')
        try { localStorage.removeItem('trackerr-milestones') } catch {}
        fetchSessions(8)
      }
    }
    window.addEventListener('message', handler)
    return () => window.removeEventListener('message', handler)
  }, [])

  const handleStart = async () => {
    if (!task.trim()) return
    setStarting(true); setStartError('')
    try {
      await startSession(task.trim(), taskDesc.trim())
      setGoals([])
      setConfirmingGoalId(null)
      try { localStorage.removeItem('trackerr-goals') } catch {}
      setMilestones([])
      setMilestoneInput('')
      try { localStorage.removeItem('trackerr-milestones') } catch {}
      setShowStartForm(false)
    }
    catch (e) { setStartError(e.message || 'Failed to start — is the backend running?') }
    finally { setStarting(false) }
  }

  const handleStop = async () => {
    setShowStartForm(false)
    setTask('')
    setTaskDesc('')
    setGoals([])
    setConfirmingGoalId(null)
    try { localStorage.removeItem('trackerr-goals') } catch {}
    setMilestones([])
    setMilestoneInput('')
    try { localStorage.removeItem('trackerr-milestones') } catch {}
    await stopSession()
    window.postMessage({ source: 'TRACKERR_DASH', type: 'STOP_SESSION', payload: {} }, '*')
    fetchSessions(5)
  }

  const filtered = filter === 'all' ? liveEvents : liveEvents.filter(ev => {
    if (filter==='nav')   return ['URL_CHANGED','TAB_SWITCHED','TAB_CREATED','TAB_CLOSED','PAGE_LOADED','DESKTOP_ACTIVITY','WINDOW_BLURRED','WINDOW_FOCUSED'].includes(ev.eventType)
    if (filter==='input') return ev.eventType.startsWith('TYPING')||ev.eventType==='INPUT_CHANGED'||ev.eventType==='SEARCH_PERFORMED'
    if (filter==='media') return ev.eventType.startsWith('MEDIA')
    if (filter==='idle')  return ['IDLE_STATE_CHANGED','EXTENDED_INACTIVITY','WINDOW_BLURRED','AWAY_LABELED'].includes(ev.eventType)
    return true
  })

  // Don't show a focus score until the model has seen enough events in this session —
  // the very first score (computed from 1-2 events) is noisy and not meaningful.
  const FOCUS_MIN_EVENTS = 8
  const focusPct = (focusState?.focusScore != null && liveEvents.length >= FOCUS_MIN_EVENTS)
    ? Math.round(focusState.focusScore * 100)
    : null

  // ── No active session: real dashboard ───────────────────────────────────────
  if (!activeSession) {
    const totalSeconds = sessions.reduce((acc, sess) => acc + (sess.durationSeconds || 0), 0)
    const totalDistractions = overview?.totalDistractions ?? sessions.reduce((acc, x) => acc + (x.distractionCount || 0), 0)
    const avgFocusPct = overview?.avgFocusScore != null
      ? Math.round(overview.avgFocusScore * 100)
      : (sessions.filter(x => x.focusScoreAvg != null).length
          ? Math.round(sessions.filter(x => x.focusScoreAvg != null).reduce((a, x) => a + x.focusScoreAvg, 0) / sessions.filter(x => x.focusScoreAvg != null).length * 100)
          : null)
    const totalSessions = overview?.totalSessions ?? sessions.length
    const distractionPct = totalSessions > 0 && avgFocusPct != null ? 100 - avgFocusPct : null

    return (
      <div className={s.page}>
        <div className={s.topBar}>
          <div>
            <h1 className={s.title}>Dashboard</h1>
          </div>
        </div>

        {/* Start-session — collapsed button by default, expands to full form */}
        <div style={{display:'flex',justifyContent:'center'}}>
          {!showStartForm ? (
            <button
              className={s.heroBtn}
              onClick={() => setShowStartForm(true)}
              style={{maxWidth:320,padding:'14px 28px'}}
            >
              <span className={s.heroBtnDot}/>Start a new session
            </button>
          ) : (
            <div className={s.heroCard} style={{width:'100%',maxWidth:480,marginTop:0}}>
              <div style={{display:'flex',alignItems:'center',justifyContent:'space-between',marginBottom:6}}>
                <div style={{display:'flex',alignItems:'center',gap:10}}>
                  <div className={s.heroMark} style={{width:24,height:24,marginBottom:0}}>
                    <div className={s.heroRing}/><div className={s.heroDot} style={{width:10,height:10}}/>
                  </div>
                  <span style={{fontSize:13,fontWeight:700,letterSpacing:.3,textTransform:'uppercase',color:'var(--text2)'}}>Start a new session</span>
                </div>
                <button
                  onClick={() => { setShowStartForm(false); setStartError('') }}
                  style={{background:'transparent',border:'none',color:'var(--text3)',fontSize:18,cursor:'pointer',padding:'2px 6px'}}
                  title="Cancel"
                >×</button>
              </div>
              <input
                className={s.heroInput}
                placeholder="What are you working on?"
                value={task}
                onChange={e => setTask(e.target.value)}
                onKeyDown={e => e.key==='Enter' && handleStart()}
                maxLength={120}
                autoFocus
              />
              <textarea
                className={s.heroTextarea}
                placeholder="Add context — goals, scope, details (optional)"
                value={taskDesc}
                onChange={e => setTaskDesc(e.target.value)}
                rows={2}
                maxLength={400}
              />
              {startError && <p className={s.heroError}>⚠ {startError}</p>}
              <button className={s.heroBtn} onClick={handleStart} disabled={starting || !task.trim()}>
                {starting ? 'Starting...' : <><span className={s.heroBtnDot}/>Start Tracking</>}
              </button>
            </div>
          )}
        </div>

        {/* Stats grid */}
        <div style={{display:'grid',gridTemplateColumns:'repeat(4,1fr)',gap:14}}>
          <StatCard label="SESSIONS"      value={totalSessions} hint="last 7 days" />
          <StatCard label="TIME TRACKED"  value={fmtDur(totalSeconds)} hint="across recent sessions" />
          <StatCard label="AVG FOCUS"     value={avgFocusPct != null ? `${avgFocusPct}%` : '—'} hint={avgFocusPct != null && avgFocusPct < 50 ? 'low — adjust prefs?' : 'rolling 7d'} accent={avgFocusPct != null && avgFocusPct < 50 ? '#ef4444' : '#10b981'} />
          <StatCard label="DISTRACTIONS"  value={totalDistractions} hint={distractionPct != null ? `${distractionPct}% of time` : 'flagged events'} accent="#f59e0b" />
        </div>

        {/* Recent sessions list */}
        <div className={s.card} style={{padding:0,overflow:'hidden',display:'flex',flexDirection:'column',minHeight:0}}>
          <div style={{padding:'14px 18px',borderBottom:'1px solid var(--border)',display:'flex',alignItems:'center',justifyContent:'space-between',flexShrink:0}}>
            <span className={s.cardLabel}>RECENT SESSIONS</span>
            <span style={{fontSize:11,color:'var(--text3)'}}>{sessions.length} shown</span>
          </div>
          {sessions.length === 0 ? (
            <p className={s.muted} style={{padding:'18px'}}>No sessions yet — start one above.</p>
          ) : (
            <div style={{maxHeight:420,overflowY:'auto'}}>
              {sessions.map(sess => {
                const focusPct = sess.focusScoreAvg != null ? Math.round(sess.focusScoreAvg * 100) : null
                const ago = relTime(sess.startedAt)
                return (
                  <div
                    key={sess.id}
                    onClick={() => setTask(sess.task)}
                    title="Click to reuse this task"
                    style={{padding:'12px 18px',borderBottom:'1px solid var(--border)',display:'grid',gridTemplateColumns:'1fr auto auto auto auto',gap:14,alignItems:'center',cursor:'pointer',transition:'background .12s'}}
                    onMouseEnter={e=>e.currentTarget.style.background='#161624cc'}
                    onMouseLeave={e=>e.currentTarget.style.background='transparent'}
                  >
                    <div style={{minWidth:0}}>
                      <div style={{fontSize:14,fontWeight:600,color:'var(--text)',whiteSpace:'nowrap',overflow:'hidden',textOverflow:'ellipsis'}}>{sess.task || 'Untitled'}</div>
                      {sess.description && <div style={{fontSize:11,color:'var(--text3)',marginTop:3,whiteSpace:'nowrap',overflow:'hidden',textOverflow:'ellipsis'}}>{sess.description}</div>}
                    </div>
                    <div style={{fontSize:12,color:'var(--text2)',fontVariantNumeric:'tabular-nums'}}>{fmtDur(sess.durationSeconds || 0)}</div>
                    <div style={{fontSize:12,color:'var(--text2)',fontVariantNumeric:'tabular-nums'}}>{sess.totalEvents || 0} events</div>
                    <div style={{fontSize:12,fontWeight:600,fontVariantNumeric:'tabular-nums',color: focusPct == null ? 'var(--text3)' : focusPct < 50 ? '#ef4444' : focusPct < 75 ? '#f59e0b' : '#10b981',minWidth:42,textAlign:'right'}}>
                      {focusPct == null ? '—' : `${focusPct}%`}
                    </div>
                    <div style={{fontSize:11,color:'var(--text3)',minWidth:62,textAlign:'right'}}>{ago}</div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </div>
    )
  }

  // ── Active session ──────────────────────────────────────────────────────────
  return (
    <div className={s.page}>
      <div className={s.topBar}>
        <div>
          <h1 className={s.title}>Dashboard</h1>
          <p className={s.subtitle}>Tracking: {activeSession.task}</p>
        </div>
        <div className={s.topRight}>
          <Timer startedAt={activeSession.startedAt} />
          <button className={s.stopBtn} onClick={handleStop}>Stop</button>
        </div>
      </div>

      <div className={s.grid}>
        <div className={s.left}>
          <div className={s.card}>
            <div className={s.cardLabel}>CURRENT TASK</div>
            <span className={s.taskName}>{activeSession.task}</span>
            {activeSession.description && <span className={s.taskDesc}>{activeSession.description}</span>}
          </div>

          <div className={`${s.card} ${focusState?.isDistracted ? s.cardRed : ''}`}>
            <div className={s.cardLabel}>FOCUS SCORE</div>
            {focusPct != null ? (
              <>
                <div className={s.scoreRow}>
                  <span className={`${s.scoreBig} ${focusState.isDistracted ? s.scoreBigRed : ''}`}>{focusPct}%</span>
                  <span className={`${s.intentBadge} ${focusState.isDistracted ? s.badgeRed : ''}`}>{focusState.intent || '—'}</span>
                </div>
                <div className={s.scoreBar}>
                  <div className={`${s.scoreBarFill} ${focusState.isDistracted ? s.barRed : ''}`} style={{ width: `${focusPct}%` }}/>
                </div>
                {focusState.explanation && <p className={s.explanation}>{focusState.explanation}</p>}
                <LabelButtons sessionId={activeSession.sessionId || activeSession.id}/>
              </>
            ) : <p className={s.muted}>Analyzing your activity...</p>}
          </div>

          <div className={s.card}>
            <div className={s.cardLabel}>MILESTONES</div>
            <div className={s.goalInputRow}>
              <input
                className={s.goalInput}
                placeholder="Add a milestone…"
                value={milestoneInput}
                onChange={e => setMilestoneInput(e.target.value)}
                onKeyDown={e => e.key === 'Enter' && addMilestone()}
                maxLength={120}
              />
              <button className={s.goalAddBtn} onClick={addMilestone} title="Add milestone">+</button>
            </div>
            {milestones.length > 0 && (
              <div className={s.milestoneList}>
                {milestones.map((m, i) => (
                  <div key={m.id} className={s.milestoneItem}>
                    <span className={s.milestoneNum}>{i + 1}</span>
                    <span className={s.goalText}>{m.text}</span>
                    <button className={s.milestoneRemove} onClick={() => removeMilestone(m.id)}>×</button>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className={s.card}>
            <div className={s.cardLabel}>SESSION GOALS</div>
            <div className={s.goalInputRow}>
              <input
                className={s.goalInput}
                placeholder="Add a goal…"
                value={goalInput}
                onChange={e => setGoalInput(e.target.value)}
                onKeyDown={e => e.key === 'Enter' && addGoal()}
                maxLength={120}
              />
              <button className={s.goalAddBtn} onClick={addGoal} title="Add goal">+</button>
            </div>
            {goals.length === 0 ? null : (
              <div className={s.goalList}>
                {goals.map(g => (
                  <div key={g.id} className={s.goalItem}>
                    {confirmingGoalId === g.id ? (
                      <div className={s.goalConfirm}>
                        <span className={s.goalConfirmText}>Completed?</span>
                        <button className={s.goalConfirmYes} onClick={() => removeGoal(g.id)}>Yes</button>
                        <button className={s.goalConfirmNo} onClick={() => setConfirmingGoalId(null)}>No</button>
                      </div>
                    ) : (
                      <>
                        <input
                          type="checkbox"
                          className={s.goalCheck}
                          onChange={() => confirmGoal(g.id)}
                        />
                        <span className={s.goalText}>{g.text}</span>
                      </>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        <div className={s.right}>
          <div className={s.feedCard}>
            <div className={s.feedTop}>
              <span className={s.cardLabel}>LIVE FEED · {liveEvents.length} events</span>
              <div className={s.filterRow}>
                {FILTERS.map(f => (
                  <button key={f} className={`${s.filterBtn} ${filter===f ? s.filterActive : ''}`} onClick={() => setFilter(f)}>{f}</button>
                ))}
                <button className={s.clearBtn} onClick={clearLiveEvents}>clear</button>
              </div>
            </div>
            <div className={s.feed}>
              {filtered.length === 0 ? (
                <div className={s.feedEmpty}>Waiting for events — switch a tab to test</div>
              ) : filtered.map((ev, i) => {
                const color = COLORS[ev.eventType] || '#6b7280'
                const d = detail(ev)
                return (
                  <div key={`${ev.timestamp}-${i}`} className={s.eventRow} style={{ borderLeftColor: color+'55' }}>
                    <span className={s.eventTime}>{fmtTime(ev.timestamp)}</span>
                    <div className={s.eventBody}>
                      <span className={s.eventType} style={{ color }}>{ev.eventType}</span>
                      {d && <span className={s.eventDetail}>{d}</span>}
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
