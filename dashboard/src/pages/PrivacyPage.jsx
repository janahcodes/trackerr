import { useState } from 'react'
import { useAuthStore, apiFetch } from '../store'
import s from './PrivacyPage.module.css'

const RECORDED = [
  ['Pages you visit in Chrome', 'address and title, to name your activities and match them to your task'],
  ['Searches', 'the words you search for, for the same reason'],
  ['How you work', 'counts and timing: keys pressed per minute, clicks, scrolling, tab switches, video play and pause'],
  ['Apps outside Chrome', 'only the app name, and only for apps you picked in Preferences (Mac helper)'],
  ['Your labels and corrections', 'to train your own model'],
]
const NEVER = [
  'What you type: keys are counted, never read. A test checks the extension on every change.',
  'What you copy, paste or select: only its length.',
  'The text on the pages you read.',
  'Screenshots, your camera or microphone.',
  'Anything sent to an outside company: Trackerr runs on your own computer. (Only if you point the optional language model setting, LLM_URL, at an online service do page titles go there.)',
]

export default function PrivacyPage() {
  const { logout } = useAuthStore()
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState(false)
  const [msg, setMsg] = useState(null)        // about the download
  const [delErr, setDelErr] = useState(null)  // about deleting
  const [busy, setBusy] = useState(false)

  async function download() {
    setMsg(null)
    try {
      const data = await apiFetch('/users/me/export')
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
      const a = Object.assign(document.createElement('a'), { href: url, download: `trackerr-export-${new Date().toISOString().slice(0, 10)}.json` })
      a.click(); URL.revokeObjectURL(url)
      setMsg({ ok: true, text: `Downloaded ${data.sessions.length} sessions, ${data.events.length} events and ${data.labels.length} labels.` })
    } catch (e) { setMsg({ ok: false, text: e.message }) }
  }

  async function remove(e) {
    e.preventDefault(); setBusy(true); setDelErr(null)
    try {
      await apiFetch('/users/me/delete', { method: 'POST', body: JSON.stringify({ password }) })
      logout(); window.location.replace('/auth')
    } catch (err) { setDelErr(err.message); setBusy(false) }
  }

  return (
    <div className={s.page}>
      <div>
        <h1 className={s.title}>Privacy</h1>
        <p className={s.sub}>What Trackerr records, what it never records, and your data to take or delete.</p>
      </div>

      <div className={s.grid}>
        <div className={s.section}>
          <div className={s.sectionTitle}>Recorded</div>
          {RECORDED.map(([what, why]) => (
            <div key={what} className={s.item}><span className={s.what}>{what}</span><span className={s.why}>{why}</span></div>
          ))}
        </div>
        <div className={s.section}>
          <div className={s.sectionTitle}>Never recorded</div>
          {NEVER.map((n) => <div key={n} className={s.never}>{n}</div>)}
        </div>
      </div>

      <div className={s.grid}>
        <div className={s.section}>
          <div className={s.sectionTitle}>Take your data</div>
          <p className={s.why}>One JSON file with your account, preferences, sessions, events, scores, labels and your model's summary. No password.</p>
          <button className={s.btn} onClick={download}>Download my data</button>
          {msg && <p className={msg.ok ? s.ok : s.err}>{msg.text}</p>}
        </div>
        <form className={`${s.section} ${s.danger}`} onSubmit={remove}>
          <div className={s.sectionTitle}>Delete my account</div>
          <p className={s.why}>Deletes your account and everything above, including your own model. This cannot be undone.</p>
          <input type="password" className={s.input} placeholder="Your password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
          <label className={s.check}><input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} /> I understand this deletes everything</label>
          <button className={s.deleteBtn} disabled={!password || !confirm || busy}>{busy ? 'Deleting…' : 'Delete everything'}</button>
          {delErr && <p className={s.err} role="alert">{delErr}</p>}
        </form>
      </div>
    </div>
  )
}
