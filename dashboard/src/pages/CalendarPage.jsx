import { useEffect, useRef, useState } from 'react'
import { useCalendarStore, apiFetch } from '../store'
import {
  format, startOfMonth, endOfMonth, eachDayOfInterval,
  startOfWeek, endOfWeek, isSameMonth, isToday, isSameDay, parseISO,
  addDays, addWeeks, subWeeks, getHours, getMinutes,
} from 'date-fns'
import s from './CalendarPage.module.css'

const EVENT_TYPES = [
  { value: 'task',        label: 'Task',        color: '#6366f1' },
  { value: 'work',        label: 'Work',        color: '#3b82f6' },
  { value: 'class',       label: 'Class',       color: '#06b6d4' },
  { value: 'meeting',     label: 'Meeting',     color: '#8b5cf6' },
  { value: 'deadline',    label: 'Deadline',    color: '#ef4444' },
  { value: 'focus_block', label: 'Focus Block', color: '#10b981' },
  { value: 'reminder',    label: 'Reminder',    color: '#f59e0b' },
  { value: 'leisure',     label: 'Leisure',     color: '#ec4899' },
]
const PRIORITIES = ['low', 'medium', 'high', 'critical']
const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
// ── Schedule-view separation ──────────────────────────────────────────────────
// Events created in the Weekly Schedule view are tracked by ID in localStorage.
// The month/Events view hides them; the Weekly view shows only them.
// This keeps the two views completely independent without backend changes.
const _SCHED_KEY = 'trackerr-sched-ids'
function getSchedIds() {
  try { return new Set(JSON.parse(localStorage.getItem(_SCHED_KEY) || '[]')) } catch { return new Set() }
}
function addSchedId(id) {
  const s = getSchedIds(); s.add(id)
  try { localStorage.setItem(_SCHED_KEY, JSON.stringify([...s])) } catch {}
}
function removeSchedId(id) {
  const s = getSchedIds(); s.delete(id)
  try { localStorage.setItem(_SCHED_KEY, JSON.stringify([...s])) } catch {}
}

const SLOT_H = 56 // fallback px per hour — ResizeObserver overrides this

function fmt12(h) {
  if (h === 0) return '12am'
  if (h === 12) return '12pm'
  return h < 12 ? `${h}am` : `${h - 12}pm`
}
function fmtTime12(date) {
  const h = getHours(date), m = getMinutes(date)
  const h12 = h === 0 ? 12 : h > 12 ? h - 12 : h
  const ampm = h < 12 ? 'am' : 'pm'
  return m === 0 ? `${h12}${ampm}` : `${h12}:${String(m).padStart(2,'0')}${ampm}`
}
const REMINDERS = [
  { value: -1,   label: 'No reminder' },
  { value: 0,    label: 'At event time' },
  { value: 5,    label: '5 min before' },
  { value: 10,   label: '10 min before' },
  { value: 15,   label: '15 min before' },
  { value: 30,   label: '30 min before' },
  { value: 60,   label: '1 hour before' },
  { value: 1440, label: '1 day before' },
]

function buildICS(events) {
  const dt = (iso) => new Date(iso).toISOString().replace(/[-:]/g, '').replace(/\.\d{3}/, '')
  const esc = (s) => (s || '').replace(/\\/g, '\\\\').replace(/\n/g, '\\n').replace(/,/g, '\\,').replace(/;/g, '\\;')
  const lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Trackerr//Calendar//EN', 'CALSCALE:GREGORIAN']
  for (const ev of events) {
    if (!ev.startDate) continue
    const end = ev.endDate || new Date(new Date(ev.startDate).getTime() + 60 * 60 * 1000).toISOString()
    lines.push('BEGIN:VEVENT')
    lines.push(`UID:${ev.id}@trackerr`)
    lines.push(`DTSTAMP:${dt(new Date().toISOString())}`)
    lines.push(`DTSTART:${dt(ev.startDate)}`)
    lines.push(`DTEND:${dt(end)}`)
    lines.push(`SUMMARY:${esc(ev.title)}`)
    if (ev.description) lines.push(`DESCRIPTION:${esc(ev.description)}`)
    if (ev.reminderMinutes != null && ev.reminderMinutes > 0) {
      lines.push('BEGIN:VALARM', 'ACTION:DISPLAY', `DESCRIPTION:${esc(ev.title)}`, `TRIGGER:-PT${ev.reminderMinutes}M`, 'END:VALARM')
    }
    lines.push('END:VEVENT')
  }
  lines.push('END:VCALENDAR')
  return lines.join('\r\n')
}

function downloadICS(filename, content) {
  const blob = new Blob([content], { type: 'text/calendar;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url; a.download = filename
  document.body.appendChild(a); a.click()
  setTimeout(() => { URL.revokeObjectURL(url); a.remove() }, 0)
}

function googleCalendarUrl(ev) {
  const dt = (iso) => new Date(iso).toISOString().replace(/[-:]/g, '').replace(/\.\d{3}/, '')
  const start = dt(ev.startDate)
  const end = dt(ev.endDate || new Date(new Date(ev.startDate).getTime() + 60 * 60 * 1000).toISOString())
  return `https://calendar.google.com/calendar/render?${new URLSearchParams({ action: 'TEMPLATE', text: ev.title || '', dates: `${start}/${end}`, details: ev.description || '' })}`
}

// Sync icon — calendar with circular arrows
function SyncIcon({ active = false, spinning = false }) {
  return (
    <svg
      width="16" height="16" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"
      style={spinning ? { animation: 'spin .8s linear infinite' } : {}}
    >
      <rect x="3" y="4" width="18" height="17" rx="2" />
      <line x1="3" y1="9" x2="21" y2="9" />
      <line x1="8" y1="2" x2="8" y2="6" />
      <line x1="16" y1="2" x2="16" y2="6" />
      {active
        ? <circle cx="12" cy="15" r="3" fill="currentColor" stroke="none" />
        : <>
            <path d="M9 14a3 3 0 0 1 5-2l1 1" />
            <path d="M15 16a3 3 0 0 1-5 2l-1-1" />
          </>}
    </svg>
  )
}

function Modal({ onClose, children }) {
  return (
    <div className={s.overlay} onClick={onClose}>
      <div className={s.modal} onClick={e => e.stopPropagation()}>{children}</div>
    </div>
  )
}

// ── Weekly timetable view ─────────────────────────────────────────────────────
function WeeklyView({ events, weekStart, onSlotClick, onEventClick }) {
  const days = Array.from({ length: 7 }, (_, i) => addDays(weekStart, i))
  const bodyRef = useRef(null)
  const [slotH, setSlotH] = useState(SLOT_H)

  // Start at 8am unless there's an event before 8am
  const eventStartHours = events.flatMap(ev => {
    try { return [getHours(parseISO(ev.startDate))] } catch { return [] }
  })
  const firstHour = eventStartHours.length > 0 ? Math.min(8, Math.min(...eventStartHours)) : 8
  const lastHour = 22
  const hours = Array.from({ length: lastHour - firstHour + 1 }, (_, i) => i + firstHour)

  // Dynamically fit all hours into the available container height
  useEffect(() => {
    const el = bodyRef.current
    if (!el) return
    const compute = () => {
      const h = el.clientHeight
      if (h > 0) setSlotH(Math.max(30, h / hours.length))
    }
    compute()
    const ro = new ResizeObserver(compute)
    ro.observe(el)
    return () => ro.disconnect()
  }, [hours.length])

  const totalH = slotH * hours.length

  const dayEvs = (day) => events.filter(ev => {
    try { return isSameDay(parseISO(ev.startDate), day) } catch { return false }
  })

  return (
    <div className={s.weekWrap} style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      {/* Day header row */}
      <div className={s.weekHead}>
        <div className={s.wGutter} />
        {days.map((day, i) => (
          <div key={i} className={`${s.wDayHead} ${isToday(day) ? s.wDayHeadToday : ''}`}>
            <span className={s.wDayName}>{format(day, 'EEE')}</span>
            <span className={`${s.wDayNum} ${isToday(day) ? s.wDayNumToday : ''}`}>{format(day, 'd')}</span>
          </div>
        ))}
      </div>

      {/* Timetable body: time gutter + 7 day columns — fills remaining height */}
      <div ref={bodyRef} className={s.weekBody} style={{ flex: 1, minHeight: 0, display: 'grid', gridTemplateColumns: '52px repeat(7,1fr)', overflow: 'hidden' }}>

        {/* Time gutter */}
        <div style={{ borderRight: '1px solid var(--border)' }}>
          {hours.map(h => (
            <div key={h} style={{ height: slotH, display: 'flex', alignItems: 'flex-start', justifyContent: 'flex-end', padding: '5px 8px 0 0', boxSizing: 'border-box', borderBottom: '1px solid var(--border)' }}>
              <span className={s.wTimeLabel}>{fmt12(h)}</span>
            </div>
          ))}
        </div>

        {/* Day columns */}
        {days.map((day, di) => (
          <div key={di} style={{ position: 'relative', height: totalH, borderLeft: '1px solid var(--border)' }}>
            {/* Hour click zones + grid lines */}
            {hours.map(h => (
              <div
                key={h}
                style={{ position: 'absolute', top: (h - firstHour) * slotH, left: 0, right: 0, height: slotH, borderBottom: '1px solid var(--border)', cursor: 'pointer', boxSizing: 'border-box' }}
                onClick={() => onSlotClick(day, h)}
              />
            ))}
            {/* Events as full-height blocks */}
            {dayEvs(day).map(ev => {
              try {
                const start = parseISO(ev.startDate)
                const end = ev.endDate ? parseISO(ev.endDate) : new Date(start.getTime() + 60 * 60000)
                const startMins = (getHours(start) - firstHour) * 60 + getMinutes(start)
                const endMins   = (getHours(end)   - firstHour) * 60 + getMinutes(end)
                const top    = (startMins / 60) * slotH
                const height = Math.max(((endMins - startMins) / 60) * slotH, 22)
                return (
                  <div
                    key={ev.id}
                    onClick={e => { e.stopPropagation(); onEventClick(ev) }}
                    title={`${ev.title}\n${fmtTime12(start)} – ${fmtTime12(end)}`}
                    style={{
                      position: 'absolute', top, left: 2, right: 2, height,
                      background: ev.color, borderRadius: 5, cursor: 'pointer',
                      overflow: 'hidden', padding: '3px 7px', zIndex: 1,
                      boxSizing: 'border-box', transition: 'opacity .1s',
                    }}
                    onMouseEnter={e => e.currentTarget.style.opacity = '.85'}
                    onMouseLeave={e => e.currentTarget.style.opacity = '1'}
                  >
                    <div style={{ fontSize: 11, fontWeight: 700, color: '#fff', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', lineHeight: 1.3 }}>{ev.title}</div>
                    {height >= 36 && (
                      <div style={{ fontSize: 10, color: 'rgba(255,255,255,.75)', lineHeight: 1.2 }}>
                        {fmtTime12(start)} – {fmtTime12(end)}
                      </div>
                    )}
                  </div>
                )
              } catch { return null }
            })}
          </div>
        ))}
      </div>
    </div>
  )
}

// ── Main component ────────────────────────────────────────────────────────────
export default function CalendarPage() {
  const { events, fetch, create, update, delete: del, subscription, fetchSubscription, subscribe, unsubscribe } = useCalendarStore()

  const [current, setCurrent] = useState(new Date())
  const [calView, setCalView] = useState('month') // 'month' | 'week'
  const [weekStart, setWeekStart] = useState(startOfWeek(new Date(), { weekStartsOn: 0 }))
  const [weekEvents, setWeekEvents] = useState([])

  const [showModal, setShowModal] = useState(false)
  const [editing, setEditing] = useState(null)
  const [saveError, setSaveError] = useState('')
  const [saving, setSaving] = useState(false)
  const [schedIds, setSchedIds] = useState(() => getSchedIds())
  const [syncMsg, setSyncMsg] = useState(null)  // null | 'synced' | 'unsynced'
  const [syncing, setSyncing] = useState(false)
  const [subUrl, setSubUrl] = useState(null)    // non-null → show subscription info modal
  const [copied, setCopied] = useState(false)

  const [form, setForm] = useState({
    title: '', description: '', eventType: 'task',
    color: '#6366f1', priority: 'medium', allDay: false,
    startDate: '', endDate: '', reminderMinutes: 15,
  })

  const year = current.getFullYear()
  const month = current.getMonth() + 1

  // Month view fetch
  useEffect(() => { if (calView === 'month') fetch(year, month) }, [year, month, calView])

  // Week view fetch — may span two calendar months
  useEffect(() => {
    if (calView !== 'week') return
    const weekEnd = addDays(weekStart, 6)
    const m1 = weekStart.getMonth() + 1, y1 = weekStart.getFullYear()
    const m2 = weekEnd.getMonth() + 1,   y2 = weekEnd.getFullYear()

    const load = async () => {
      try {
        const d1 = await apiFetch(`/calendar?year=${y1}&month=${m1}`)
        if (m1 === m2 && y1 === y2) {
          setWeekEvents(d1 || [])
        } else {
          const d2 = await apiFetch(`/calendar?year=${y2}&month=${m2}`)
          const merged = [...(d1 || []), ...(d2 || [])]
          const seen = new Set()
          setWeekEvents(merged.filter(e => { if (seen.has(e.id)) return false; seen.add(e.id); return true }))
        }
      } catch (_) {}
    }
    load()
  }, [calView, weekStart])

  // Refresh week events after a create/update in week view
  useEffect(() => {
    if (calView === 'week') {
      setWeekEvents([...weekEvents]) // shallow trigger; real refresh is in the fetch effect
    }
  }, [events])

  useEffect(() => { fetchSubscription() }, [])

  // ── Subscription handlers ──────────────────────────────────────────────────
  const handleSubscribe = async () => {
    setSyncing(true)
    try {
      const r = await subscribe()
      if (r?.token) {
        // macOS Calendar silently upgrades webcal:// → https:// on Ventura/Sonoma,
        // which fails for local HTTP backends. Instead we show the plain http:// URL
        // so the user can paste it into Calendar.app → File → New Calendar Subscription,
        // which lets them choose http:// explicitly.
        const httpUrl = `http://${window.location.hostname}:8000/api/calendar/feed.ics?token=${r.token}`
        setSubUrl(httpUrl)
        setSyncMsg('synced')
      }
    } catch (_) {}
    setSyncing(false)
  }

  const handleUnsubscribe = async () => {
    if (!confirm('Stop syncing? Your device calendar will no longer auto-update.')) return
    useCalendarStore.setState({ subscription: { subscribed: false, token: null } })
    setSyncMsg('unsynced')
    setTimeout(() => setSyncMsg(null), 3000)
    try { await unsubscribe() } catch (_) {}
  }

  const handleCopyUrl = () => {
    if (!subUrl) return
    navigator.clipboard.writeText(subUrl).then(() => {
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    })
  }

  // ── Calendar helpers ───────────────────────────────────────────────────────
  const days = eachDayOfInterval({
    start: startOfWeek(startOfMonth(current)),
    end: endOfWeek(endOfMonth(current)),
  })

  const getDayEvs = (day) =>
    monthEvents.filter(ev => { try { return isSameDay(parseISO(ev.startDate), day) } catch { return false } })

  const openCreate = (day) => {
    setEditing(null); setSaveError('')
    setForm({ title: '', description: '', eventType: 'task', color: '#6366f1', priority: 'medium', allDay: false, startDate: format(day, "yyyy-MM-dd'T'09:00"), endDate: format(day, "yyyy-MM-dd'T'10:00"), reminderMinutes: 15 })
    setShowModal(true)
  }

  const openSlot = (day, hour) => {
    setEditing(null); setSaveError('')
    const endHour = Math.min(hour + 1, 23)
    setForm({ title: '', description: '', eventType: 'task', color: '#6366f1', priority: 'medium', allDay: false, startDate: format(day, `yyyy-MM-dd'T'${String(hour).padStart(2,'0')}:00`), endDate: format(day, `yyyy-MM-dd'T'${String(endHour).padStart(2,'0')}:00`), reminderMinutes: 15 })
    setShowModal(true)
  }

  const openEdit = (ev) => {
    setEditing(ev); setSaveError('')
    setForm({ title: ev.title, description: ev.description || '', eventType: ev.eventType, color: ev.color, priority: ev.priority, allDay: ev.allDay, startDate: ev.startDate?.slice(0, 16) || '', endDate: ev.endDate?.slice(0, 16) || '', reminderMinutes: ev.reminderMinutes ?? 15 })
    setShowModal(true)
  }

  const handleSave = async () => {
    if (!form.title.trim()) return
    if (!form.startDate) { setSaveError('Please select a date and time'); return }
    const dt = new Date(form.startDate)
    if (isNaN(dt.getTime())) { setSaveError('Invalid date — please re-select'); return }
    setSaving(true); setSaveError('')
    try {
      const reminder = form.reminderMinutes === -1 ? null : form.reminderMinutes
      const endDt = form.endDate ? new Date(form.endDate) : new Date(dt.getTime() + 60 * 60000)
      const payload = { title: form.title, description: form.description, eventType: form.eventType, color: form.color, priority: form.priority, allDay: form.allDay, startDate: dt.toISOString(), endDate: endDt.toISOString(), reminderMinutes: reminder }
      if (editing) {
        await update(editing.id, payload)
      } else {
        const created = await create(payload)
        // Tag events created in weekly view so they only appear there
        if (calView === 'week') {
          addSchedId(created.id)
          setSchedIds(getSchedIds())
        }
      }
      setShowModal(false)
      // Refresh week events after save
      if (calView === 'week') {
        const weekEnd = addDays(weekStart, 6)
        const m1 = weekStart.getMonth() + 1, y1 = weekStart.getFullYear()
        const m2 = weekEnd.getMonth() + 1,   y2 = weekEnd.getFullYear()
        const d1 = await apiFetch(`/calendar?year=${y1}&month=${m1}`).catch(() => [])
        if (m1 === m2 && y1 === y2) {
          setWeekEvents(d1 || [])
        } else {
          const d2 = await apiFetch(`/calendar?year=${y2}&month=${m2}`).catch(() => [])
          const merged = [...(d1 || []), ...(d2 || [])]
          const seen = new Set()
          setWeekEvents(merged.filter(e => { if (seen.has(e.id)) return false; seen.add(e.id); return true }))
        }
      }
    } catch (e) {
      setSaveError(e.message || 'Failed to save')
    } finally {
      setSaving(false)
    }
  }

  const handleDelete = async (id) => {
    if (!confirm('Delete this event?')) return
    removeSchedId(id)
    setSchedIds(getSchedIds())
    await del(id); setShowModal(false)
  }

  // Month view: exclude schedule-view events
  const monthEvents = events.filter(ev => !schedIds.has(ev.id))
  // Weekly view: include only schedule-view events
  const filteredWeekEvents = weekEvents.filter(ev => schedIds.has(ev.id))

  const upcoming = monthEvents
    .filter(ev => !ev.completed && new Date(ev.startDate) >= new Date())
    .sort((a, b) => new Date(a.startDate) - new Date(b.startDate))
    .slice(0, 8)

  // ── Render ─────────────────────────────────────────────────────────────────
  return (
    <div className={s.page}>
      {/* Header */}
      <div className={s.header}>
        <h1 className={s.title}>Calendar</h1>
        <button
          className={s.syncBtn}
          style={subscription?.subscribed
            ? { border: '1px solid #10b98155', color: '#10b981' }
            : { border: '1px solid #252538', color: '#c7c7d3' }}
          onClick={subscription?.subscribed
            // Already synced — re-show the URL so they can copy it again or unsync
            ? () => { const t = subscription.token; if (t) setSubUrl(`http://${window.location.hostname}:8000/api/calendar/feed.ics?token=${t}`) }
            : handleSubscribe}
          title={subscription?.subscribed ? 'View sync URL / unsync' : 'Sync to your device calendar'}
          disabled={syncing}
        >
          <SyncIcon active={subscription?.subscribed} spinning={syncing} />
          {syncMsg === 'unsynced' && (
            <span style={{ fontSize: 11, fontWeight: 600, marginLeft: 4 }}>Unsynced</span>
          )}
        </button>
      </div>

      {/* View tabs */}
      <div className={s.tabs}>
        <button
          className={`${s.tab} ${calView === 'month' ? s.tabActive : ''}`}
          onClick={() => setCalView('month')}
        >Events</button>
        <button
          className={`${s.tab} ${calView === 'week' ? s.tabActive : ''}`}
          onClick={() => setCalView('week')}
        >Weekly Schedule</button>
      </div>

      {/* ── Month / Events view ── */}
      {calView === 'month' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>

          {/* Upcoming strip — compact */}
          <div className={s.sidebar} style={{ width: 'auto', padding: '10px 14px' }}>
            <div className={s.sideLabel} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
              <span>UPCOMING</span>
              {upcoming.length > 0 && <span style={{ fontSize: 10, color: 'var(--text3)', fontWeight: 500 }}>{upcoming.length} events</span>}
            </div>
            {upcoming.length === 0 ? (
              <p className={s.noData} style={{ margin: 0, fontSize: 11 }}>No upcoming events — click any day to add one.</p>
            ) : (
              <div style={{ display: 'flex', gap: 8, overflowX: 'auto', paddingBottom: 2 }}>
                {upcoming.map(ev => (
                  <div
                    key={ev.id}
                    onClick={() => openEdit(ev)}
                    style={{
                      flex: '0 0 155px', padding: '7px 10px', borderRadius: 8, cursor: 'pointer',
                      background: ev.color + '18', border: `1px solid ${ev.color}44`,
                      borderLeft: `3px solid ${ev.color}`, display: 'flex', flexDirection: 'column', gap: 3,
                      transition: 'background .12s',
                    }}
                    onMouseEnter={e => e.currentTarget.style.background = ev.color + '28'}
                    onMouseLeave={e => e.currentTarget.style.background = ev.color + '18'}
                  >
                    <span style={{ fontSize: 11, fontWeight: 600, color: 'var(--text)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{ev.title}</span>
                    <span style={{ fontSize: 10, color: 'var(--text2)' }}>{format(parseISO(ev.startDate), 'MMM d · h:mm a')}</span>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Month calendar — centered, slightly smaller */}
          <div className={s.calCard} style={{ maxWidth: 920, margin: '0 auto', width: '100%' }}>
            <div className={s.monthNav}>
              <button className={s.navBtn} onClick={() => setCurrent(d => new Date(d.getFullYear(), d.getMonth() - 1, 1))}>‹</button>
              <span className={s.monthTitle}>{format(current, 'MMMM yyyy')}</span>
              <button className={s.navBtn} onClick={() => setCurrent(d => new Date(d.getFullYear(), d.getMonth() + 1, 1))}>›</button>
            </div>
            <div className={s.dayHeaders}>{DAYS.map(d => <span key={d} className={s.dayHdr}>{d}</span>)}</div>
            <div className={s.grid}>
              {days.map((day, i) => {
                const dayEvs = getDayEvs(day)
                return (
                  <div
                    key={i}
                    className={`${s.day} ${!isSameMonth(day, current) ? s.otherMonth : ''} ${isToday(day) ? s.today : ''}`}
                    onClick={() => openCreate(day)}
                    style={{ minHeight: 84 }}
                  >
                    <span className={s.dayNum}>{format(day, 'd')}</span>
                    <div className={s.dayEvs}>
                      {dayEvs.slice(0, 3).map(ev => (
                        <div
                          key={ev.id}
                          className={`${s.chip} ${ev.completed ? s.chipDone : ''}`}
                          // Fully opaque background, white text for readability
                          style={{ background: ev.color, borderColor: ev.color, color: '#fff' }}
                          onClick={e => { e.stopPropagation(); openEdit(ev) }}
                        >{ev.title}</div>
                      ))}
                      {dayEvs.length > 3 && <span className={s.more}>+{dayEvs.length - 3}</span>}
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      )}

      {/* ── Weekly Schedule view ── */}
      {calView === 'week' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14, height: 'calc(100vh - 170px)' }}>
          {/* Week navigation */}
          <div className={s.calCard} style={{ padding: '12px 18px', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <button className={s.navBtn} onClick={() => setWeekStart(d => subWeeks(d, 1))}>‹</button>
            <span className={s.monthTitle}>
              {format(weekStart, 'MMM d')} – {format(addDays(weekStart, 6), 'MMM d, yyyy')}
            </span>
            <div style={{ display: 'flex', gap: 8 }}>
              <button className={s.navBtn} onClick={() => setWeekStart(startOfWeek(new Date(), { weekStartsOn: 0 }))} title="Jump to today" style={{ fontSize: 10, padding: '0 8px', width: 'auto' }}>Today</button>
              <button className={s.navBtn} onClick={() => setWeekStart(d => addWeeks(d, 1))}>›</button>
            </div>
          </div>

          <div style={{ flex: 1, minHeight: 0 }}>
            <WeeklyView
              events={filteredWeekEvents}
              weekStart={weekStart}
              onSlotClick={openSlot}
              onEventClick={openEdit}
            />
          </div>
        </div>
      )}

      {/* ── Event modal ── */}
      {showModal && (
        <Modal onClose={() => setShowModal(false)}>
          <div className={s.modalHdr}>
            <h2 className={s.modalTitle}>{editing ? 'Edit Event' : 'New Event'}</h2>
            <button className={s.closeBtn} onClick={() => setShowModal(false)}>✕</button>
          </div>
          <div className={s.modalForm}>
            <div className={s.field}>
              <label className={s.label}>TITLE</label>
              <input className={s.input} placeholder="Event title..." value={form.title} onChange={e => setForm(f => ({ ...f, title: e.target.value }))} autoFocus />
            </div>
            <div className={s.field}>
              <label className={s.label}>DESCRIPTION</label>
              <textarea className={s.textarea} placeholder="Add details..." rows={2} value={form.description} onChange={e => setForm(f => ({ ...f, description: e.target.value }))} />
            </div>
            <div className={s.row2}>
              <div className={s.field}>
                <label className={s.label}>TYPE</label>
                <select className={s.select} value={form.eventType}
                  onChange={e => { const t = EVENT_TYPES.find(t => t.value === e.target.value); setForm(f => ({ ...f, eventType: e.target.value, color: t?.color || f.color })) }}>
                  {EVENT_TYPES.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}
                </select>
              </div>
              <div className={s.field}>
                <label className={s.label}>PRIORITY</label>
                <select className={s.select} value={form.priority} onChange={e => setForm(f => ({ ...f, priority: e.target.value }))}>
                  {PRIORITIES.map(p => <option key={p} value={p}>{p}</option>)}
                </select>
              </div>
            </div>
            <div className={s.row2}>
              <div className={s.field}>
                <label className={s.label}>START TIME</label>
                <input type="datetime-local" className={s.input} value={form.startDate} onChange={e => setForm(f => ({ ...f, startDate: e.target.value }))} />
              </div>
              <div className={s.field}>
                <label className={s.label}>END TIME</label>
                <input type="datetime-local" className={s.input} value={form.endDate} onChange={e => setForm(f => ({ ...f, endDate: e.target.value }))} />
              </div>
            </div>
            <div className={s.field}>
              <label className={s.label}>REMINDER</label>
              <select className={s.select} value={form.reminderMinutes} onChange={e => setForm(f => ({ ...f, reminderMinutes: parseInt(e.target.value) }))}>
                {REMINDERS.map(r => <option key={r.value} value={r.value}>{r.label}</option>)}
              </select>
            </div>
            {saveError && <p className={s.saveError}>⚠ {saveError}</p>}
            {editing && (
              <div style={{ display: 'flex', gap: 8, marginTop: 2, flexWrap: 'wrap' }}>
                <a href={googleCalendarUrl(editing)} target="_blank" rel="noopener noreferrer"
                  style={{ padding: '6px 12px', background: '#0f0f17', border: '1px solid #252538', borderRadius: 6, color: '#c7c7d3', fontSize: 11, textDecoration: 'none' }}>
                  Add to Google Calendar
                </a>
                <button type="button"
                  onClick={() => downloadICS(`${(editing.title || 'event').replace(/[^a-z0-9]+/gi, '_')}.ics`, buildICS([editing]))}
                  style={{ padding: '6px 12px', background: '#0f0f17', border: '1px solid #252538', borderRadius: 6, color: '#c7c7d3', fontSize: 11, cursor: 'pointer' }}>
                  Download .ics
                </button>
              </div>
            )}
            <div className={s.modalActions}>
              {editing && <button className={s.deleteBtn} onClick={() => handleDelete(editing.id)}>Delete</button>}
              <button className={s.saveBtn} onClick={handleSave} disabled={saving || !form.title.trim()}>
                {saving ? 'Saving...' : editing ? 'Update' : 'Create Event'}
              </button>
            </div>
          </div>
        </Modal>
      )}

      {/* ── Subscription URL modal ── */}
      {subUrl && (
        <Modal onClose={() => setSubUrl(null)}>
          <div className={s.modalHdr}>
            <h2 className={s.modalTitle}>Sync to Your Calendar</h2>
            <button className={s.closeBtn} onClick={() => setSubUrl(null)}>✕</button>
          </div>

          {/* Why webcal:// fails note */}
          <p style={{ fontSize: 12, color: 'var(--text3)', marginBottom: 16, lineHeight: 1.6 }}>
            macOS Calendar upgrades <code style={{ fontSize: 11, background: 'var(--bg3)', padding: '1px 5px', borderRadius: 4 }}>webcal://</code> to HTTPS on modern systems, which won't work for a local dev server. Use the URL below instead.
          </p>

          {/* URL box + copy */}
          <div style={{ display: 'flex', gap: 8, marginBottom: 20 }}>
            <input
              readOnly
              value={subUrl}
              style={{ flex: 1, background: 'var(--bg3)', border: '1px solid var(--border)', borderRadius: 6, color: 'var(--text2)', fontSize: 11, padding: '8px 10px', fontFamily: 'monospace', outline: 'none' }}
              onClick={e => e.target.select()}
            />
            <button
              onClick={handleCopyUrl}
              style={{ padding: '8px 14px', background: copied ? '#10b98120' : 'var(--bg3)', border: `1px solid ${copied ? '#10b98155' : 'var(--border)'}`, borderRadius: 6, color: copied ? '#10b981' : 'var(--text2)', fontSize: 12, fontWeight: 600, cursor: 'pointer', whiteSpace: 'nowrap', transition: 'all .15s' }}
            >{copied ? '✓ Copied' : 'Copy'}</button>
          </div>

          {/* Step-by-step instructions */}
          <div style={{ background: 'var(--bg3)', border: '1px solid var(--border)', borderRadius: 8, padding: '14px 16px', marginBottom: 16 }}>
            <p style={{ fontSize: 11, fontWeight: 700, color: 'var(--text3)', textTransform: 'uppercase', letterSpacing: .8, marginBottom: 10 }}>How to subscribe in macOS Calendar</p>
            {[
              'Open Calendar.app',
              'In the menu bar: File → New Calendar Subscription…',
              'Paste the URL above and click Subscribe',
              'Set a refresh interval (e.g. every 5 min) and click OK',
            ].map((step, i) => (
              <div key={i} style={{ display: 'flex', gap: 10, alignItems: 'flex-start', marginBottom: i < 3 ? 8 : 0 }}>
                <span style={{ width: 20, height: 20, borderRadius: '50%', background: 'var(--accent-dim)', border: '1px solid #6366f133', color: 'var(--accent)', fontSize: 10, fontWeight: 700, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>{i + 1}</span>
                <span style={{ fontSize: 12, color: 'var(--text2)', lineHeight: 1.5 }}>{step}</span>
              </div>
            ))}
          </div>

          {/* Also works with Google Calendar */}
          <p style={{ fontSize: 11, color: 'var(--text3)', lineHeight: 1.5 }}>
            Also works with Google Calendar → Other calendars → From URL.
          </p>

          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 16 }}>
            <button
              className={s.deleteBtn}
              onClick={() => { setSubUrl(null); handleUnsubscribe() }}
              style={{ fontSize: 11 }}
            >Unsync calendar</button>
            <button className={s.saveBtn} onClick={() => setSubUrl(null)}>Done</button>
          </div>
        </Modal>
      )}
    </div>
  )
}
