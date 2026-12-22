import { Component } from 'react'
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { useAuthStore } from './store'
import Layout from './components/Layout'
import AuthPage from './pages/AuthPage'
import DashboardPage from './pages/DashboardPage'
import AnalyticsPage from './pages/AnalyticsPage'
import CalendarPage from './pages/CalendarPage'
import PreferencesPage from './pages/PreferencesPage'
import PrivacyPage from './pages/PrivacyPage'
import './index.css'

class ErrorBoundary extends Component {
  state = { error: null }
  static getDerivedStateFromError(error) { return { error } }
  render() {
    if (this.state.error) {
      return (
        <div style={{ minHeight:'100vh', display:'flex', flexDirection:'column', alignItems:'center', justifyContent:'center', gap:16, background:'#07070d', color:'#f1f1f8', padding:32, fontFamily:'Plus Jakarta Sans,sans-serif' }}>
          <div style={{ fontSize:32 }}>⚠️</div>
          <h2 style={{ fontSize:20, fontWeight:700 }}>Something went wrong</h2>
          <pre style={{ background:'#161624', border:'1px solid #252538', borderRadius:8, padding:'12px 16px', fontSize:11, color:'#ef4444', maxWidth:600, overflow:'auto', whiteSpace:'pre-wrap' }}>
            {this.state.error?.message}{'\n'}{this.state.error?.stack?.split('\n').slice(0,6).join('\n')}
          </pre>
          <button onClick={() => { this.setState({ error:null }); window.location.reload() }}
            style={{ padding:'10px 20px', background:'#6366f1', border:'none', borderRadius:8, color:'#fff', fontWeight:600, cursor:'pointer', fontSize:14 }}>
            Reload Page
          </button>
        </div>
      )
    }
    return this.props.children
  }
}

function ProtectedRoute({ children }) {
  const isAuthenticated = useAuthStore(s => s.isAuthenticated)
  if (!isAuthenticated) return <Navigate to="/auth" replace />
  return children
}

export default function App() {
  return (
    <ErrorBoundary>
      <BrowserRouter>
        <Routes>
          <Route path="/auth" element={<AuthPage />} />
          <Route path="/" element={<ProtectedRoute><Layout /></ProtectedRoute>}>
            <Route index element={<DashboardPage />} />
            <Route path="analytics" element={<AnalyticsPage />} />
            <Route path="calendar" element={<CalendarPage />} />
            <Route path="preferences" element={<PreferencesPage />} />
            <Route path="privacy" element={<PrivacyPage />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </ErrorBoundary>
  )
}
