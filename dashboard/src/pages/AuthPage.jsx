import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuthStore } from '../store'
import s from './AuthPage.module.css'

export default function AuthPage() {
  const [mode, setMode] = useState('login')
  const [form, setForm] = useState({ email: '', username: '', password: '' })
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const { login, register } = useAuthStore()
  const navigate = useNavigate()

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError(''); setLoading(true)
    try {
      if (mode === 'login') await login(form.email, form.password)
      else await register(form.email, form.username, form.password)
      navigate('/')
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className={s.page}>
      <div className={s.bg}><div className={s.g1}/><div className={s.g2}/></div>
      <div className={s.card}>
        <div className={s.header}>
          <div className={s.logoMark}><span className={s.logoRing}/><span className={s.logoDot}/></div>
          <h1 className={s.title}>Trackerr</h1>
          <p className={s.sub}>Focus deeply. Build consistently.</p>
        </div>
        <div className={s.tabs}>
          <button className={`${s.tab} ${mode==='login' ? s.tabActive : ''}`} onClick={() => setMode('login')}>Sign In</button>
          <button className={`${s.tab} ${mode==='register' ? s.tabActive : ''}`} onClick={() => setMode('register')}>Register</button>
        </div>
        <form className={s.form} onSubmit={handleSubmit}>
          <div className={s.field}>
            <label className={s.label}>EMAIL</label>
            <input type="email" className={s.input} placeholder="you@example.com" value={form.email} onChange={e => setForm(f=>({...f,email:e.target.value}))} required />
          </div>
          {mode === 'register' && (
            <div className={s.field}>
              <label className={s.label}>USERNAME</label>
              <input type="text" className={s.input} placeholder="username" value={form.username} onChange={e => setForm(f=>({...f,username:e.target.value}))} required />
            </div>
          )}
          <div className={s.field}>
            <label className={s.label}>PASSWORD</label>
            <input type="password" className={s.input} placeholder={mode === 'login' ? '••••••••' : 'At least 10 characters'} value={form.password} onChange={e => setForm(f=>({...f,password:e.target.value}))} required />
          </div>
          {error && <div className={s.error}>{error}</div>}
          <button className={s.btn} type="submit" disabled={loading}>
            {loading ? 'Loading...' : mode === 'login' ? 'Sign In' : 'Create Account'}
          </button>
        </form>
      </div>
    </div>
  )
}
