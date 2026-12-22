import { useEffect, useState } from 'react'
import { useAnalyticsStore } from '../store'
import {
  LineChart, Line, AreaChart, Area, BarChart, Bar,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Cell
} from 'recharts'
import styles from './AnalyticsPage.module.css'
import DayByActivity from '../components/DayByActivity'

const PERIODS = [
  { label: '7D', value: 7 },
  { label: '14D', value: 14 },
  { label: '30D', value: 30 },
]

const CustomTooltip = ({ active, payload, label }) => {
  if (!active || !payload?.length) return null
  return (
    <div className={styles.tooltip}>
      <p className={styles.tooltipLabel}>{label}</p>
      {payload.map((p, i) => (
        <p key={i} style={{ color: p.color }} className={styles.tooltipVal}>
          {p.name}: {typeof p.value === 'number' ? p.value.toFixed(p.value < 1 ? 2 : 0) : p.value}
        </p>
      ))}
    </div>
  )
}

function StatCard({ label, value, sub, accent }) {
  return (
    <div className={styles.statCard}>
      <span className={styles.statLabel}>{label}</span>
      <span className={styles.statVal} style={accent ? { color: accent } : {}}>{value}</span>
      {sub && <span className={styles.statSub}>{sub}</span>}
    </div>
  )
}

function fmtSeconds(s) {
  if (!s) return '—'
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  return h > 0 ? `${h}h ${m}m` : `${m}m`
}

function Change({ value, unit = '', better = 'up', hadLastWeek = true }) {
  if (!hadLastWeek) return <span className={styles.changeFlat}>no data last week</span>
  if (value == null || value === 0) return <span className={styles.changeFlat}>same as last week</span>
  const good = better === 'up' ? value > 0 : value < 0
  return <span className={good ? styles.changeGood : styles.changeBad}>{value > 0 ? '+' : ''}{value}{unit} vs last week</span>
}

function WeekCompare({ weekly }) {
  const w = weekly?.thisWeek, c = weekly?.change || {}, l = weekly?.lastWeek || {}
  const had = (k) => l[k] != null && (k !== 'avgFocus' && k !== 'distractedShare' ? l.sessions > 0 : true)
  const pct = (x) => (x == null ? '—' : `${Math.round(x * 100)}%`)
  return (
    <div className={styles.chartCard}>
      <div className={styles.chartLabel}>THIS WEEK (LAST 7 DAYS)</div>
      {!w ? <p className={styles.noData}>No data yet</p> : (
        <div className={styles.weekGrid}>
          <div><span className={styles.weekVal}>{pct(w.avgFocus)}</span><span className={styles.weekName}>average focus</span>
            <Change value={c.avgFocus == null ? null : Math.round(c.avgFocus * 100)} unit=" pts" hadLastWeek={had('avgFocus')} /></div>
          <div><span className={styles.weekVal}>{fmtSeconds(Math.round(w.minutes) * 60)}</span><span className={styles.weekName}>in sessions</span>
            <Change value={c.minutes == null ? null : Math.round(w.minutes) - Math.round(l.minutes || 0)} unit=" min" hadLastWeek={had('minutes')} /></div>
          <div><span className={styles.weekVal}>{w.sessions}</span><span className={styles.weekName}>sessions</span>
            <Change value={c.sessions} hadLastWeek={had('sessions')} /></div>
          <div><span className={styles.weekVal}>{pct(w.distractedShare)}</span><span className={styles.weekName}>of the time distracted</span>
            <Change value={c.distractedShare == null ? null : Math.round(c.distractedShare * 100)} unit=" pts" better="down" hadLastWeek={had('distractedShare')} /></div>
        </div>
      )}
    </div>
  )
}

function PullsAway({ kinds, period }) {
  const list = kinds?.kinds || []
  return (
    <div className={styles.chartCard}>
      <div className={styles.chartLabel}>WHAT PULLS YOU AWAY (LAST {period} DAYS)</div>
      {!list.length ? <p className={styles.noData}>No distractions found yet</p> : list.map((k) => (
        <div key={k.kind} className={styles.kindRow}>
          <span className={styles.kindName}>{k.kind}</span>
          <span className={styles.kindTrack}><span className={styles.kindBar} style={{ width: `${Math.round(k.share * 100)}%` }} /></span>
          <span className={styles.kindPct}>{Math.round(k.share * 100)}%</span>
        </div>
      ))}
      {list.length > 0 && <p className={styles.kindNote}>Share of the times you were scored as distracted, by what you were doing.</p>}
    </div>
  )
}

export default function AnalyticsPage() {
  const { overview, topSites, dailyTrend, distractionPatterns, kinds, weekly, isLoading, fetchAll } = useAnalyticsStore()
  const [period, setPeriod] = useState(7)

  useEffect(() => {
    fetchAll(period)
    const interval = setInterval(() => fetchAll(period), 15_000)
    // Also refresh immediately whenever the user switches back to this tab
    const onVisible = () => { if (document.visibilityState === 'visible') fetchAll(period) }
    document.addEventListener('visibilitychange', onVisible)
    return () => { clearInterval(interval); document.removeEventListener('visibilitychange', onVisible) }
  }, [period])

  const avgFocusPct = overview?.avgFocusScore != null ? Math.round(overview.avgFocusScore * 100) : null
  const focusColor = avgFocusPct != null ? (avgFocusPct >= 70 ? '#00ff88' : avgFocusPct >= 45 ? '#ffcc00' : '#ff3366') : '#555577'

  const hourData = Array.from({ length: 24 }, (_, h) => {
    const match = distractionPatterns?.byHour?.find(r => r.hour === h)
    return { hour: `${String(h).padStart(2, '0')}:00`, distractions: match?.count || 0 }
  })

  const trendData = dailyTrend.map(d => ({
    date: d.date?.slice(5) || '',
    focus: d.avgFocusScore != null ? Math.round(d.avgFocusScore * 100) : null,
    sessions: d.sessions,
    focusTime: Math.round((d.totalFocusSeconds || 0) / 60),
  }))

  return (
    <div className={styles.page}>
      <div className={styles.header}>
        <div>
          <h1 className={styles.title}>Analytics</h1>
          <p className={styles.subtitle}>Your focus patterns and productivity insights</p>
        </div>
        <div className={styles.periodTabs}>
          {PERIODS.map(p => (
            <button
              key={p.value}
              className={`${styles.periodBtn} ${period === p.value ? styles.periodActive : ''}`}
              onClick={() => setPeriod(p.value)}
            >
              {p.label}
            </button>
          ))}
        </div>
      </div>

      {isLoading && <div className={styles.loading}>Loading analytics...</div>}

      <DayByActivity />

      <div className={styles.chartsGrid}>
        <WeekCompare weekly={weekly} />
        <PullsAway kinds={kinds} period={period} />
      </div>

      {/* Overview stats */}
      <div className={styles.statsGrid}>
        <StatCard label="Avg Focus Score" value={avgFocusPct != null ? `${avgFocusPct}%` : '—'} accent={focusColor} sub="across all sessions" />
        <StatCard label="Sessions" value={overview?.totalSessions ?? '—'} sub={`last ${period} days`} />
        <StatCard label="Focus Time" value={fmtSeconds(overview?.totalFocusSeconds)} sub="productive time" accent="#00e5ff" />
        <StatCard label="Distractions" value={overview?.totalDistractions ?? '—'} accent="#ff3366" sub="detected events" />
        <StatCard label="Total Events" value={overview?.totalEvents?.toLocaleString() ?? '—'} sub="actions tracked" />
      </div>

      {/* Charts row */}
      <div className={styles.chartsGrid}>
        {/* Focus trend */}
        <div className={styles.chartCard}>
          <div className={styles.chartLabel}>FOCUS SCORE TREND</div>
          <ResponsiveContainer width="100%" height={180}>
            <AreaChart data={trendData} margin={{ top: 8, right: 8, bottom: 0, left: -20 }}>
              <defs>
                <linearGradient id="focusGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#00e5ff" stopOpacity={0.3} />
                  <stop offset="95%" stopColor="#00e5ff" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#252538" />
              <XAxis dataKey="date" tick={{ fill: '#55556a', fontSize: 10, fontFamily: 'Space Mono' }} />
              <YAxis domain={[0, 100]} tick={{ fill: '#55556a', fontSize: 10, fontFamily: 'Space Mono' }} />
              <Tooltip content={<CustomTooltip />} />
              <Area type="monotone" dataKey="focus" name="Focus %" stroke="#00e5ff" fill="url(#focusGrad)" strokeWidth={2} dot={false} connectNulls />
            </AreaChart>
          </ResponsiveContainer>
        </div>

        {/* Focus time */}
        <div className={styles.chartCard}>
          <div className={styles.chartLabel}>DAILY FOCUS TIME (MINUTES)</div>
          <ResponsiveContainer width="100%" height={180}>
            <BarChart data={trendData} margin={{ top: 8, right: 8, bottom: 0, left: -20 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#252538" />
              <XAxis dataKey="date" tick={{ fill: '#55556a', fontSize: 10, fontFamily: 'Space Mono' }} />
              <YAxis tick={{ fill: '#55556a', fontSize: 10, fontFamily: 'Space Mono' }} />
              <Tooltip content={<CustomTooltip />} />
              <Bar dataKey="focusTime" name="Minutes" fill="#7c3aed" radius={[3, 3, 0, 0]}>
                {trendData.map((_, i) => (
                  <Cell key={i} fill={`hsl(${260 + i * 3}, 80%, 55%)`} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Bottom row */}
      <div className={styles.bottomGrid}>
        {/* Distraction by hour */}
        <div className={styles.chartCard}>
          <div className={styles.chartLabel}>DISTRACTIONS BY HOUR</div>
          <ResponsiveContainer width="100%" height={160}>
            <BarChart data={hourData} margin={{ top: 8, right: 8, bottom: 0, left: -20 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#252538" />
              <XAxis dataKey="hour" tick={{ fill: '#55556a', fontSize: 9, fontFamily: 'Space Mono' }} interval={2} />
              <YAxis tick={{ fill: '#55556a', fontSize: 9, fontFamily: 'Space Mono' }} />
              <Tooltip content={<CustomTooltip />} />
              <Bar dataKey="distractions" name="Distractions" fill="#ff3366" radius={[2, 2, 0, 0]} opacity={0.8} />
            </BarChart>
          </ResponsiveContainer>
        </div>

        {/* Top sites */}
        <div className={styles.sitesCard}>
          <div className={styles.chartLabel}>TOP SITES BY ACTIVITY</div>
          <div className={styles.sitesList}>
            {topSites.length === 0 ? (
              <p className={styles.noData}>No data yet</p>
            ) : (
              topSites.map((site, i) => {
                const maxCount = topSites[0]?.eventCount || 1
                const pct = Math.round((site.eventCount / maxCount) * 100)
                return (
                  <div key={i} className={styles.siteRow}>
                    <div className={styles.siteInfo}>
                      <span className={styles.siteRank}>#{i + 1}</span>
                      <span className={styles.siteDomain}>{site.domain}</span>
                    </div>
                    <div className={styles.siteBar}>
                      <div
                        className={styles.siteBarFill}
                        style={{ width: `${pct}%`, background: '#00e5ff66' }}
                      />
                    </div>
                    <span className={styles.siteCount}>{site.eventCount}</span>
                  </div>
                )
              })
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
