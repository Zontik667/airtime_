import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../App.jsx'
import { api, fmtCm, fmtDate, fmtMs } from '../services/api'
import { Alert, HeightNote, Stat } from '../components/ui.jsx'

export default function Dashboard() {
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    setData(null)
    if (!user) return
    Promise.all([api.get('/api/progress'), api.get('/api/results')])
      .then(([stats, results]) => setData({ stats, recent: results.slice(0, 4) }))
      .catch((e) => setError(e.message))
  }, [user])
  const s = data?.stats

  return (
    <div className="space-y-10">
      <section className="rise relative overflow-hidden py-8 sm:py-14">
        <svg className="pointer-events-none absolute right-0 top-0 hidden h-full w-1/2 md:block" viewBox="0 0 400 300" preserveAspectRatio="xMidYMax meet" aria-hidden="true">
          <path d="M40 270 Q200 -190 360 270" fill="none" stroke="#29a8ff" strokeWidth="2" strokeDasharray="1 11" strokeLinecap="round" />
          <path d="M10 271H390" stroke="#252932" strokeWidth="2" />
          <circle cx="40" cy="270" r="6" fill="#29a8ff" /><circle cx="360" cy="270" r="6" fill="#29a8ff" />
          <circle cx="200" cy="40" r="8" fill="#fff" />
          <text x="40" y="294" fill="#8d94a3" fontSize="12" textAnchor="middle">TAKEOFF</text>
          <text x="360" y="294" fill="#8d94a3" fontSize="12" textAnchor="middle">LANDING</text>
        </svg>
        <h1 className="relative max-w-2xl font-display text-5xl font-bold uppercase leading-[0.95] sm:text-7xl">
          Measure your jump.<br /><span className="text-volt">Improve your performance.</span>
        </h1>
        <p className="relative mt-5 max-w-xl text-mute">Track your airtime, analyze your jumping performance and monitor your progress with AI-powered technology.</p>
        <div className="relative mt-7 flex flex-wrap gap-3">
          <Link to="/live" className="btn btn-primary">START LIVE TEST</Link>
          <Link to="/test" className="btn">UPLOAD VIDEO</Link>
        </div>
      </section>

      {error && <Alert>{error}</Alert>}
      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Personal best" value={fmtMs(s?.best_air_time_ms)} unit="ms air time" hint={!s?.total && 'No saved jumps yet'} />
        <Stat label="Average air time" value={fmtMs(s?.avg_air_time_ms)} unit="ms" hint={!s?.total && 'Appears after your first jump'} />
        <Stat label="Estimated jump height" value={fmtCm(s?.best_height_cm)} unit="cm best" hint={!s?.total && 'Calculated from air time'} />
        <Stat label="Total jumps" value={s ? s.total : '—'} unit="saved" hint={user === null && 'Sign in to keep statistics'} />
      </section>

      <section>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="label">Recent jumps</h2>
          {data?.recent.length > 0 && <Link to="/progress" className="text-sm text-volt">All results →</Link>}
        </div>
        {data?.recent.length ? (
          <ul className="card divide-y divide-line py-1">
            {data.recent.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-x-6 gap-y-1 py-3">
                <span className="num text-3xl text-volt">{fmtMs(r.air_time_ms)}<span className="ml-1 font-sans text-xs text-mute">ms</span></span>
                <span className="num text-3xl">{fmtCm(r.estimated_height_cm)}<span className="ml-1 font-sans text-xs text-mute">cm</span></span>
                <span className="ml-auto text-xs text-mute">{r.analysis_type === 'live' ? 'Live' : 'Video'} · {fmtDate(r.created_at)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <div className="card py-10 text-center text-sm text-mute">
            {user === null ? <><Link to="/profile" className="text-volt">Create a profile</Link> to save jumps and see them here.</> : 'Nothing here yet. Measure a jump and save it.'}
          </div>
        )}
      </section>
      <HeightNote />
    </div>
  )
}
