import { create } from 'zustand'
import { persist } from 'zustand/middleware'

const API = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api` : '/api'

// Tracks the most-recently-stopped session so polling can't accidentally resurrect it.
// Persisted to localStorage so it survives a page refresh — otherwise a zombie session
// in the DB would re-appear every time the user reloads the dashboard.
const _stopKey = 'trackerr-stopped-session'
function _loadStop() {
  try { return JSON.parse(localStorage.getItem(_stopKey) || 'null') || { id:null, at:0 } }
  catch { return { id:null, at:0 } }
}
function _saveStop(id) {
  try { localStorage.setItem(_stopKey, JSON.stringify({ id, at: Date.now() })) } catch {}
}
function _isJustStopped(id) {
  const s = _loadStop()
  return s.id === id && Date.now() - s.at < 5 * 60_000 // 5 minute cooldown
}

async function apiFetch(path, options = {}) {
  const token = useAuthStore.getState().token
  const res = await fetch(`${API}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  })
  if (res.status === 401) {
    useAuthStore.getState().logout()
    window.location.replace('/auth')
    throw new Error('Session expired — please log in again')
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `Request failed: ${res.status}`)
  }
  return res.json()
}

export const useAuthStore = create(
  persist(
    (set) => ({
      token: null,
      user: null,
      isAuthenticated: false,

      login: async (email, password) => {
  const data = await apiFetch('/users/login', { method: 'POST', body: JSON.stringify({ email, password }) })
        set({ token: data.token, user: { id: data.userId, username: data.username, email: data.email }, isAuthenticated: true })
        return data
      },

      register: async (email, username, password) => {
  const data = await apiFetch('/users/register', { method: 'POST', body: JSON.stringify({ email, username, password }) })
        set({ token: data.token, user: { id: data.userId, username: data.username, email: data.email }, isAuthenticated: true })
        return data
      },

      logout: () => set({ token: null, user: null, isAuthenticated: false }),
    }),
    { name: 'trackerr-auth' }
  )
)

export const useSessionStore = create((set, get) => ({
  activeSession: null,
  sessions: [],
  focusState: null,
  liveEvents: [],

  fetchActiveSession: async () => {
    try {
      const data = await apiFetch('/sessions/active')
      // Don't resurrect a session the user just stopped — survives refresh via localStorage.
      // If the backend still shows it active, force-stop it again.
      if (data?.sessionId && _isJustStopped(data.sessionId)) {
        try { await apiFetch(`/sessions/${data.sessionId}/stop`, { method: 'POST' }) } catch (_) {}
        set({ activeSession: null })
        return
      }
      set({ activeSession: data })
    } catch (_) {
      set({ activeSession: null })
    }
  },

  startSession: async (task, description = '') => {
    const data = await apiFetch('/sessions/start', { method: 'POST', body: JSON.stringify({ task, description, at: Date.now() }) })
    // Clear focusState so the previous session's score doesn't bleed into the new session
    set({ activeSession: data, liveEvents: [], focusState: null })
    // Notify the extension immediately with the task name so the sidepanel updates
    // without waiting for the 15-second background sync cycle.
    try {
      const authToken = useAuthStore.getState().token
      window.postMessage({
        source: 'TRACKERR_DASH',
        type: 'SET_SESSION',
        payload: { sessionId: data.sessionId, task: task || data.task || '', description: description || '', authToken }
      }, '*')
    } catch (_) {}
    return data
  },

  stopSession: async () => {
    const { activeSession } = get()
    if (activeSession?.sessionId) _saveStop(activeSession.sessionId)
    set({ activeSession: null, focusState: null, liveEvents: [] })
    if (!activeSession?.sessionId) return
    for (let attempt = 0; attempt < 3; attempt++) {
      try {
        await apiFetch(`/sessions/${activeSession.sessionId}/stop`, { method: 'POST' })
        // Belt-and-suspenders: also clean up any other zombie active sessions for this user
        try { await apiFetch('/sessions/stop-all', { method: 'POST' }) } catch (_) {}
        return
      } catch (e) {
        console.warn(`stopSession API error (attempt ${attempt + 1}):`, e?.message)
        await new Promise(r => setTimeout(r, 500))
      }
    }
  },

  stopAllActive: async () => {
    try { await apiFetch('/sessions/stop-all', { method: 'POST' }) }
    catch (e) { console.warn('stopAllActive error:', e?.message) }
    set({ activeSession: null, focusState: null, liveEvents: [] })
  },

  fetchSessions: async (limit = 20) => {
    try {
      const data = await apiFetch(`/sessions?limit=${limit}`)
      set({ sessions: data || [] })
    } catch (_) {}
  },

  fetchFocusState: async () => {
    const { activeSession, focusState } = get()
    if (!activeSession?.sessionId) return
    try {
      const data = await apiFetch(`/sessions/${activeSession.sessionId}/focus`)
      // Sticky distraction: once flagged as distracted, keep showing as distracted
      // until focus score genuinely recovers above 60% — prevents the score creeping
      // back up while the user is still watching a movie / off task.
      const wasDistracted = focusState?.isDistracted === true
      const nowDistracted = data.isDistracted === true
      const focusPct = data.focusScore ?? 0
      const stickyDistracted = wasDistracted && focusPct < 0.60 ? true : nowDistracted
      set({ focusState: { ...data, isDistracted: stickyDistracted } })
    } catch (_) {}
  },

  pushLiveEvent: (event) => {
    // Only display meaningful navigation/typing/idle events in the dashboard feed.
    // The backend still receives and stores ALL events — this filter is display-only.
    const DISPLAY_EVENTS = new Set([
      'TAB_CREATED', 'TAB_CLOSED', 'TAB_SWITCHED', 'URL_CHANGED',
      'TYPING_STOPPED', 'WINDOW_BLURRED', 'WINDOW_FOCUSED', 'EXTENDED_INACTIVITY',
      'DESKTOP_ACTIVITY', 'AWAY_LABELED',
    ])
    if (!event || !DISPLAY_EVENTS.has(event.eventType)) return
    set(state => {
      // Deduplicate: skip if we already have this exact event (same timestamp + type).
      // This prevents double-display when both the push relay and poll relay deliver the same event.
      const key = `${event.timestamp}:${event.eventType}`
      if (state.liveEvents.some(e => `${e.timestamp}:${e.eventType}` === key)) return state
      return { liveEvents: [event, ...state.liveEvents].slice(0, 500) }
    })
  },

  clearLiveEvents: () => set({ liveEvents: [] }),

  clearDistraction: () => set(state => ({
    focusState: state.focusState ? { ...state.focusState, isDistracted: false } : null,
  })),
}))

export const useAnalyticsStore = create((set) => ({
  overview: null,
  topSites: [],
  dailyTrend: [],
  distractionPatterns: null,
  kinds: null,
  weekly: null,
  isLoading: false,

  fetchAll: async (days = 7) => {
    set({ isLoading: true })
    const tz = new Date().getTimezoneOffset()   // so days and hours are local, not UTC
    const [a, b, c, d, e, f] = await Promise.allSettled([
      apiFetch(`/analytics/overview?days=${days}`),
      apiFetch(`/analytics/top-sites?days=${days}&limit=10`),
      apiFetch(`/analytics/daily-trend?days=${days}&offset_min=${tz}`),
      apiFetch(`/analytics/distraction-patterns?days=${days}&offset_min=${tz}`),
      apiFetch(`/analytics/distraction-kinds?days=${days}`),
      apiFetch(`/analytics/weekly`),
    ])
    const ok = (r, fallback) => (r.status === 'fulfilled' ? r.value : fallback)
    set({
      overview: ok(a, null), topSites: ok(b, []), dailyTrend: ok(c, []),
      distractionPatterns: ok(d, null), kinds: ok(e, null), weekly: ok(f, null),
      isLoading: false,
    })
  },
}))

export const useCalendarStore = create((set) => ({
  events: [],
  subscription: { subscribed: false, token: null },

  fetch: async (year, month) => {
    const data = await apiFetch(`/calendar?year=${year}&month=${month}`)
    set({ events: data || [] })
  },

  create: async (payload) => {
    const data = await apiFetch('/calendar', { method: 'POST', body: JSON.stringify(payload) })
    set(state => ({ events: [...state.events, data] }))
    return data
  },

  update: async (id, payload) => {
    const data = await apiFetch(`/calendar/${id}`, { method: 'PATCH', body: JSON.stringify(payload) })
    set(state => ({ events: state.events.map(e => e.id === id ? data : e) }))
    return data
  },

  delete: async (id) => {
    await apiFetch(`/calendar/${id}`, { method: 'DELETE' })
    set(state => ({ events: state.events.filter(e => e.id !== id) }))
  },

  fetchSubscription: async () => {
    try { set({ subscription: await apiFetch('/calendar/subscription') }) } catch (_) {}
  },
  subscribe: async () => {
    const data = await apiFetch('/calendar/subscribe', { method: 'POST' })
    set({ subscription: data })
    return data
  },
  unsubscribe: async () => {
    const data = await apiFetch('/calendar/subscribe', { method: 'DELETE' })
    set({ subscription: data })
    return data
  },
}))

export const usePrefsStore = create((set) => ({
  prefs: null,

  fetch: async () => {
    const data = await apiFetch('/preferences')
    set({ prefs: data })
    return data
  },

  update: async (payload) => {
    const data = await apiFetch('/preferences', { method: 'PATCH', body: JSON.stringify(payload) })
    set({ prefs: data })
    return data
  },
}))

export { apiFetch }
