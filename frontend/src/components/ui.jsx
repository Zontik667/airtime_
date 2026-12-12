import { Link } from 'react-router-dom'
import { fmtCm, fmtDate, fmtMs } from '../services/api'

export const Alert = ({ tone = 'bad', children }) => {
  const c = { bad: 'border-bad/40 bg-bad/10', warn: 'border-warn/40 bg-warn/10', info: 'border-volt/40 bg-volt/10' }[tone]
  return <div role="alert" className={`rounded-xl border px-4 py-3 text-sm ${c}`}>{children}</div>
}

export const Stat = ({ label, value, unit, hint }) => (
  <div className="card">
    <div className="label">{label}</div>
    <div className="mt-3 flex items-baseline gap-1.5">
      <span className={`num text-5xl ${value === '—' ? 'text-mute' : ''}`}>{value}</span>
      {value !== '—' && <span className="text-sm text-mute">{unit}</span>}
    </div>
    {hint && <div className="mt-2 text-xs text-mute">{hint}</div>}
  </div>
)

const PART_NAMES = {
  visibility: 'Foot visibility', contact_separation: 'Feet clearly off floor', flight_path: 'Free-fall hip path',
  time_resolution: 'Time resolution', floor_level: 'Same floor level', camera_steadiness: 'Steady camera',
}

const Row = ({ k, v }) => (
  <div className="flex justify-between gap-3 border-t border-line py-2 text-sm">
    <span className="text-mute">{k}</span><span className="tabular-nums">{v}</span>
  </div>
)

export function ResultCard({ jump, type, date, title = 'Result', children }) {
  return (
    <article className="card rise">
      <div className="flex items-center justify-between">
        <span className="label">{title}</span>
        <span className="label text-volt">{type === 'live' ? 'Live Camera' : 'Video Upload'}</span>
      </div>
      <div className="mt-4 grid grid-cols-2 gap-4">
        <div>
          <div className="label">Air time</div>
          <div className="mt-1"><span className="num text-6xl text-volt">{fmtMs(jump.air_time_ms)}</span> <span className="text-mute">ms</span></div>
        </div>
        <div>
          <div className="label">Est. jump height</div>
          <div className="mt-1"><span className="num text-6xl">{fmtCm(jump.height_cm)}</span> <span className="text-mute">cm</span></div>
        </div>
      </div>
      <div className="mt-4">
        <Row k="Takeoff" v={`${jump.takeoff.toFixed(3)} s`} />
        <Row k="Landing" v={`${jump.landing.toFixed(3)} s`} />
        <Row k={type === 'live' ? 'Processed FPS' : 'Video FPS'} v={Math.round(type === 'live' ? 1000 / jump.resolution_ms : jump.fps)} />
        <Row k="Time resolution" v={`±${jump.resolution_ms.toFixed(1)} ms`} />
        {jump.air_time_est_ms != null && (
          <Row k="Interpolated (estimate)" v={`${fmtMs(jump.air_time_est_ms)} ms · ${fmtCm(jump.height_est_cm)} cm`} />
        )}
        <Row k="Confidence" v={jump.confidence == null ? 'Set by hand' : `${jump.confidence}%`} />
        {date && <Row k="Measured" v={fmtDate(date)} />}
      </div>
      {jump.confidence_parts && (
        <details className="mt-2 text-xs text-mute">
          <summary className="cursor-pointer">How confidence is scored</summary>
          <p className="my-2">A detection-quality score, not a probability that the number is correct.</p>
          {Object.entries(jump.confidence_parts).map(([k, v]) => (
            <Row key={k} k={PART_NAMES[k]} v={`${Math.round(v * 100)}%`} />
          ))}
        </details>
      )}
      {jump.warnings?.length > 0 && (
        <div className="mt-3 space-y-2">{jump.warnings.map((w) => <Alert key={w} tone="warn">{w}</Alert>)}</div>
      )}
      {children && <div className="mt-4 flex flex-wrap items-center gap-3">{children}</div>}
    </article>
  )
}

export const SignInNote = ({ what }) => (
  <Alert tone="info">
    <Link to="/profile" className="font-semibold text-volt underline">Sign in or create a profile</Link> to {what}.
  </Alert>
)

export const HeightNote = () => (
  <p className="text-xs leading-relaxed text-mute">
    Estimated Jump Height = g·T²/8. It assumes your centre of mass is at the same height at takeoff and landing.
    Tucking your legs or landing bent makes it differ from the real rise.
  </p>
)
