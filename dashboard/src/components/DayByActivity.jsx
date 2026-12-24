import { useEffect, useState } from 'react'
import { apiFetch } from '../store'
import styles from './DayByActivity.module.css'

const today = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}
const fmt = (m) => (m >= 60 ? `${Math.floor(m / 60)}h ${Math.round(m % 60)}m` : m > 0 && m < 1 ? '<1m' : `${Math.round(m)}m`)
const QUIET = new Set(['Away', 'Not named yet', 'Outside Chrome', 'Paused'])

export default function DayByActivity() {
  const [date, setDate] = useState(today())
  const [day, setDay] = useState(null)
  const [error, setError] = useState('')
  const [open, setOpen] = useState(false)

  useEffect(() => {
    let live = true
    const load = () =>
      apiFetch(`/activity/day?date=${date}&offset_min=${new Date(`${date}T12:00`).getTimezoneOffset()}`)
        .then((d) => { if (live) { setDay(d); setError('') } })
        .catch((e) => live && setError(e.message))
    load()
    const t = date === today() ? setInterval(load, 60_000) : null
    return () => { live = false; t && clearInterval(t) }
  }, [date])

  const max = Math.max(1, ...(day?.activities || []).map((a) => a.minutes))
  return (
    <div className={styles.card}>
      <div className={styles.head}>
        <div>
          <div className={styles.label}>YOUR DAY BY ACTIVITY</div>
          {day && <div className={styles.sub}>{fmt(day.trackedMinutes)} active{day.pausedMinutes ? `, ${fmt(day.pausedMinutes)} paused` : ''}{day.awayMinutes ? `, ${fmt(day.awayMinutes)} away` : ''}</div>}
        </div>
        <input className={styles.date} type="date" value={date} max={today()} onChange={(e) => e.target.value && setDate(e.target.value)} />
      </div>
      {error && <div className={styles.empty}>{error}</div>}
      {day && !day.activities.length && <div className={styles.empty}>No sessions on this day.</div>}
      {day?.activities.map((a) => (
        <div key={a.activity} className={styles.row} title={a.examples.join('\n')}>
          <span className={`${styles.name} ${QUIET.has(a.activity) ? styles.quiet : ''}`}>{a.activity}</span>
          <span className={styles.track}><span className={`${styles.bar} ${QUIET.has(a.activity) ? styles.quietBar : ''}`} style={{ width: `${(a.minutes / max) * 100}%` }} /></span>
          <span className={styles.mins}>{fmt(a.minutes)}</span>
        </div>
      ))}
      {day?.activities.some((a) => a.activity === 'Not named yet') && (
        <div className={styles.hint}>"Not named yet" is time the model was not sure about. Name those lines in the side panel and it learns.</div>
      )}
      {day?.sessions.length > 0 && (
        <button className={styles.toggle} onClick={() => setOpen(!open)}>{open ? 'Hide' : 'Show'} each session ({day.sessions.length})</button>
      )}
      {open && day.sessions.map((s) => (
        <div key={s.id} className={styles.session}>
          <div className={styles.task}>{s.task || 'Untitled session'} <span>{fmt(s.total)}</span></div>
          <div className={styles.parts}>{Object.entries(s.minutes).map(([k, v]) => `${k} ${fmt(v)}`).join(' · ')}</div>
        </div>
      ))}
    </div>
  )
}
