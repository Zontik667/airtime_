import { useCallback, useEffect, useState } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { useAuth } from '../App.jsx'
import { api, fmtCm, fmtDate, fmtMs, localDay } from '../services/api'
import { Alert, SignInNote, Stat } from '../components/ui.jsx'

const mean = (a) => (a.length ? a.reduce((x, y) => x + y, 0) / a.length : null)

function Chart({ title, unit, data, dataKey, digits }) {
  return (
    <div className="card">
      <div className="label">{title} ({unit})</div>
      <div className="mt-4 h-64">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: -14 }}>
            <CartesianGrid stroke="#252932" vertical={false} />
            <XAxis dataKey="n" stroke="#8d94a3" fontSize={11} tickLine={false} />
            <YAxis stroke="#8d94a3" fontSize={11} tickLine={false} axisLine={false} domain={['auto', 'auto']} />
            <Tooltip contentStyle={{ background: '#191c22', border: '1px solid #252932', borderRadius: 12 }}
              formatter={(v) => [`${v.toFixed(digits)} ${unit}`, title]}
              labelFormatter={(n) => `Jump ${n} · ${data[n - 1] ? fmtDate(data[n - 1].created_at) : ''}`} />
            <Line dataKey={dataKey} stroke="#29a8ff" strokeWidth={2} dot={{ r: 3, fill: '#29a8ff' }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}

export default function Progress() {
  const { user } = useAuth()
  const [rows, setRows] = useState(null)
  const [error, setError] = useState('')
  const [dates, setDates] = useState(['', ''])
  const [video, setVideo] = useState(null)

  const load = useCallback(() => api.get('/api/results').then(setRows).catch((e) => setError(e.message)), [])
  useEffect(() => { if (user) load() }, [user, load])

  if (user === undefined) return <p className="text-mute">Loading…</p>
  if (!user) return <div className="space-y-5"><h1 className="h1">Progress</h1><SignInNote what="track your progress" /></div>

  const data = [...(rows ?? [])].reverse().map((r, i) => ({ ...r, n: i + 1 }))
  const days = [...new Set(data.map((r) => localDay(r.created_at)))]
  const pick = [dates[0] || days.at(-2) || days[0], dates[1] || days.at(-1)]
  const stats = pick.map((d) => {
    const v = data.filter((r) => localDay(r.created_at) === d)
    return { count: v.length, best: v.length ? Math.max(...v.map((r) => r.air_time_ms)) : null,
      avg: mean(v.map((r) => r.air_time_ms)), height: v.length ? Math.max(...v.map((r) => r.estimated_height_cm)) : null }
  })

  const remove = async (id) => {
    if (!window.confirm('Delete this result? A video kept only for it is deleted too.')) return
    try { await api.del(`/api/results/${id}`); setVideo(null); await load() } catch (e) { setError(e.message) }
  }

  return (
    <div className="space-y-6">
      <h1 className="h1">Progress</h1>
      {error && <Alert>{error}</Alert>}
      <div className="grid gap-3 sm:grid-cols-3">
        <Stat label="Best result" value={data.length ? fmtMs(Math.max(...data.map((r) => r.air_time_ms))) : '—'} unit="ms" />
        <Stat label="Average" value={fmtMs(mean(data.map((r) => r.air_time_ms)))} unit="ms" />
        <Stat label="Tests performed" value={rows ? data.length : '—'} unit="saved jumps" />
      </div>

      {data.length === 0 ? (
        <div className="card py-12 text-center text-sm text-mute">{rows ? 'No saved jumps yet. Charts appear after your first saved result.' : 'Loading…'}</div>
      ) : (
        <>
          <div className="grid gap-5 lg:grid-cols-2">
            <Chart title="Air time" unit="ms" data={data} dataKey="air_time_ms" digits={0} />
            <Chart title="Estimated jump height" unit="cm" data={data} dataKey="estimated_height_cm" digits={1} />
          </div>

          <div className="card">
            <div className="label">Compare two dates</div>
            <div className="mt-3 grid grid-cols-2 gap-3">
              {[0, 1].map((i) => (
                <select key={i} className="field" aria-label={`Date ${i + 1}`} value={pick[i] ?? ''} onChange={(e) => setDates(i ? [pick[0], e.target.value] : [e.target.value, pick[1]])}>
                  {days.map((d) => <option key={d}>{d}</option>)}
                </select>
              ))}
            </div>
            <table className="mt-3 w-full text-sm tabular-nums">
              <tbody>
                {[['Jumps', 'count', (v) => v, ''], ['Best air time', 'best', fmtMs, 'ms'], ['Average air time', 'avg', fmtMs, 'ms'], ['Best est. height', 'height', fmtCm, 'cm']].map(([name, k, f, u]) => (
                  <tr key={k} className="border-t border-line">
                    <td className="py-2 text-mute">{name}</td>
                    <td>{f(stats[0][k])} {u}</td>
                    <td>{f(stats[1][k])} {u}</td>
                    <td className="text-right text-volt">{k !== 'count' && pick[0] !== pick[1] && stats[0][k] != null && stats[1][k] != null ? `${stats[1][k] >= stats[0][k] ? '+' : ''}${(stats[1][k] - stats[0][k]).toFixed(k === 'height' ? 1 : 0)} ${u}` : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {days.length < 2 && <p className="mt-2 text-xs text-mute">Save jumps on another day to compare.</p>}
          </div>

          {video && (
            <div className="card">
              <video src={`/api/saved-videos/${video}`} controls autoPlay muted playsInline className="mx-auto max-h-[60vh] max-w-full rounded-xl" />
              <button className="btn btn-sm mt-3" onClick={() => setVideo(null)}>Close video</button>
            </div>
          )}

          <div className="card overflow-x-auto">
            <div className="label">History</div>
            <table className="mt-3 w-full min-w-[640px] text-left text-sm tabular-nums">
              <thead className="text-xs text-mute"><tr>{['Date', 'Air time', 'Est. height', 'FPS', 'Confidence', 'Type', ''].map((h, i) => <th key={i} className="pb-2 font-medium">{h}</th>)}</tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id} className="border-t border-line">
                    <td className="py-2.5">{fmtDate(r.created_at)}</td>
                    <td className="font-semibold text-volt">{fmtMs(r.air_time_ms)} ms</td>
                    <td>{fmtCm(r.estimated_height_cm)} cm</td>
                    <td>{Math.round(r.video_fps)}</td>
                    <td>{r.confidence == null ? 'manual' : `${r.confidence}%`}</td>
                    <td>{r.analysis_type === 'live' ? 'Live Camera' : 'Video Upload'}</td>
                    <td className="space-x-2 whitespace-nowrap text-right">
                      {r.video_id && <button className="btn btn-sm" onClick={() => setVideo(r.video_id)}>Video</button>}
                      <button className="btn btn-sm btn-danger" onClick={() => remove(r.id)}>Delete</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
