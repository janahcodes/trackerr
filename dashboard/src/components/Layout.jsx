import { Outlet, NavLink, useNavigate } from 'react-router-dom'
import { useAuthStore, useSessionStore } from '../store'
import { useEffect, useRef } from 'react'
import s from './Layout.module.css'

// Feather-style SVG icons — match the dark minimal aesthetic better than emojis
function NavIcon({ name }) {
  const p = { width: 15, height: 15, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round', strokeLinejoin: 'round' }
  if (name === 'Dashboard')
    return <svg {...p}><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>
  if (name === 'Analytics')
    return <svg {...p}><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/><line x1="2" y1="20" x2="22" y2="20"/></svg>
  if (name === 'Calendar')
    return <svg {...p}><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>
  if (name === 'Preferences')
    return <svg {...p}><line x1="4" y1="6" x2="20" y2="6"/><line x1="4" y1="12" x2="20" y2="12"/><line x1="4" y1="18" x2="20" y2="18"/><circle cx="8" cy="6" r="2" fill="currentColor" stroke="none"/><circle cx="16" cy="12" r="2" fill="currentColor" stroke="none"/><circle cx="8" cy="18" r="2" fill="currentColor" stroke="none"/></svg>
  if (name === 'Privacy')
    return <svg {...p}><rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>
  return null
}

const NAV = [
  { to: '/',            label: 'Dashboard' },
  { to: '/analytics',   label: 'Analytics' },
  { to: '/calendar',    label: 'Calendar' },
  { to: '/preferences', label: 'Preferences' },
  { to: '/privacy',     label: 'Privacy' },
]

export default function Layout() {
  const { user, logout } = useAuthStore()
  const { activeSession, focusState, fetchActiveSession, fetchFocusState, pushLiveEvent } = useSessionStore()
  const navigate = useNavigate()
  const wsRef = useRef(null)
  const pollRef = useRef(null)

  useEffect(() => { fetchActiveSession() }, [])

  useEffect(() => {
    if (!activeSession?.sessionId) {
      if (wsRef.current) { wsRef.current.close(); wsRef.current = null }
      clearInterval(pollRef.current)
      return
    }
    const token = useAuthStore.getState().token
    const sid = activeSession.sessionId
    const connect = () => {
      try {
        const ws = new WebSocket(`ws://localhost:8000/ws/session/${sid}?token=${token}`)
        wsRef.current = ws
        ws.onmessage = e => {
          try {
            const m = JSON.parse(e.data)
            if (m.type === 'event') pushLiveEvent(m.event)
            if (m.type === 'focus_update') useSessionStore.setState({ focusState: m.data })
          } catch (_) {}
        }
        ws.onclose = () => {
          setTimeout(() => {
            if (useSessionStore.getState().activeSession?.sessionId === sid) connect()
          }, 3000)
        }
      } catch (_) {}
    }
    connect()
    pollRef.current = setInterval(fetchFocusState, 5000)
    return () => {
      if (wsRef.current) wsRef.current.close()
      clearInterval(pollRef.current)
    }
  }, [activeSession?.sessionId])

  const pct = focusState?.focusScore != null ? Math.round(focusState.focusScore * 100) : null
  const distracted = focusState?.isDistracted

  return (
    <div className={s.shell}>
      <aside className={s.sidebar}>
        <div className={s.top}>
          <div className={s.logo}>
            <div className={s.logoMark}>
              <span className={s.logoRing} />
              <span className={s.logoDot} />
            </div>
            <span className={s.logoText}>Trackerr</span>
          </div>
          {activeSession && (
            <div className={s.liveBadge}>
              <span className={s.liveDot} />
              <span>Recording</span>
            </div>
          )}
        </div>

        <nav className={s.nav}>
          {NAV.map(item => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === '/'}
              className={({ isActive }) => `${s.navItem} ${isActive ? s.navActive : ''}`}
            >
              <span className={s.navIcon}><NavIcon name={item.label} /></span>
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>

        {pct != null && (
          <div className={s.focusMeter}>
            <div className={s.mRow}>
              <span className={s.mLabel}>Focus</span>
              <span className={`${s.mVal} ${distracted ? s.mRed : ''}`}>{pct}%</span>
            </div>
            <div className={s.mTrack}>
              <div
                className={`${s.mFill} ${distracted ? s.mFillRed : ''}`}
                style={{ width: `${pct}%` }}
              />
            </div>
            {focusState?.intent && <div className={s.mIntent}>{focusState.intent}</div>}
          </div>
        )}

        <div className={s.userRow}>
          <div className={s.avatar}>{user?.username?.[0]?.toUpperCase() || 'U'}</div>
          <div className={s.userInfo}>
            <span className={s.userName}>{user?.username}</span>
            <span className={s.userEmail}>{user?.email}</span>
          </div>
          <button
            className={s.logoutBtn}
            onClick={() => { logout(); navigate('/auth') }}
            title="Logout"
          >⏻</button>
        </div>
      </aside>

      <main className={s.main}>
        {distracted && (
          <div className={s.distractionBar}>
            <span>⚡</span>
            <span>Distraction detected — {focusState?.explanation || 'Return to your task'}</span>
          </div>
        )}
        <div className={s.content}>
          <Outlet />
        </div>
      </main>
    </div>
  )
}
