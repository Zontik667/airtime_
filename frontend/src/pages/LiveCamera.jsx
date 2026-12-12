import { useCallback, useEffect, useRef, useState } from 'react'
import { useAuth } from '../App.jsx'
import { api, fmtCm, fmtMs } from '../services/api'
import { drawSkeleton } from '../services/skeleton'
import { createPoseLandmarker } from '../services/pose'
import { Alert, HeightNote, ResultCard, SignInNote } from '../components/ui.jsx'

// kept while the app is open, so visiting Profile to sign in does not lose jumps
let sessionJumps = []

const CAMERA_ERRORS = {
  NotAllowedError: 'Camera access was denied. Allow the camera for this site in the browser settings and try again.',
  NotFoundError: 'No camera was found on this device.',
  NotReadableError: 'The camera is busy. Close other apps that use it and try again.',
  OverconstrainedError: 'The selected camera is not available.',
}
const STEPS = ['READY', 'BODY DETECTED', 'TAKEOFF DETECTED', 'LANDING DETECTED', 'RESULT READY']

export default function LiveCamera() {
  const { user } = useAuth()
  const video = useRef(null)
  const canvas = useRef(null)
  const session = useRef(null)
  const [phase, setPhase] = useState('off') // off | starting | on
  const [devices, setDevices] = useState([])
  const [deviceId, setDeviceId] = useState('')
  const [status, setStatus] = useState({ state: 'no_body', step: -1, body: false })
  const [fps, setFps] = useState({ camera: null, processing: null })
  const [jumps, setJumps] = useState(sessionJumps)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [mirror, setMirror] = useState(true)
  const [model, setModel] = useState('full')

  useEffect(() => { sessionJumps = jumps }, [jumps])

  const stop = useCallback(() => {
    const s = session.current
    session.current = null
    if (s) {
      s.dead = true
      s.stream?.getTracks().forEach((t) => t.stop())
      s.ws?.close()
      s.landmarker?.close()
    }
    if (video.current) video.current.srcObject = null
    canvas.current?.getContext('2d').clearRect(0, 0, canvas.current.width, canvas.current.height)
    setPhase('off')
  }, [])
  useEffect(() => stop, [stop])

  const start = async (wanted = deviceId, variant = model) => {
    stop()
    setError(''); setNotice(''); setPhase('starting')
    setStatus({ state: 'no_body', step: -1, body: false })
    const s = { dead: false, times: [], waiting: 0 }
    session.current = s
    const fail = (msg) => { if (!s.dead) { stop(); setError(msg) } }
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error('This page cannot access a camera. Open it on localhost or over HTTPS.')
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { ...(wanted ? { deviceId: { exact: wanted } } : { facingMode: 'user' }), width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 120 } },
      })
      if (s.dead) return stream.getTracks().forEach((t) => t.stop())
      s.stream = stream
      const track = stream.getVideoTracks()[0]
      track.onended = () => fail('The camera was disconnected.')
      video.current.srcObject = stream
      await video.current.play()
      const all = await navigator.mediaDevices.enumerateDevices()
      if (s.dead) return
      setDevices(all.filter((d) => d.kind === 'videoinput'))
      setDeviceId(track.getSettings().deviceId ?? '')
      setFps({ camera: track.getSettings().frameRate ?? null, processing: null })

      const landmarker = await createPoseLandmarker(variant)
      if (s.dead) return landmarker.close()
      s.landmarker = landmarker

      const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/live`)
      s.ws = ws
      await new Promise((res, rej) => { ws.onopen = res; ws.onerror = () => rej(new Error('Cannot connect to the server.')) })
      if (s.dead) return
      ws.onclose = () => fail('The connection to the server was lost.')
      ws.onmessage = (m) => onServer(s, JSON.parse(m.data))
      setPhase('on')
      loop(s)
    } catch (e) {
      fail(CAMERA_ERRORS[e.name] || e.message || 'Could not start the camera.')
    }
  }

  const onServer = (s, msg) => {
    s.waiting = Math.max(0, s.waiting - 1)
    const now = performance.now()
    for (const e of msg.events) {
      if (e.type === 'takeoff') { s.step = 2; s.hold = now + 5000; setNotice('') }
      if (e.type === 'landing') s.step = 3
      if (e.type === 'result') {
        s.step = 4; s.hold = now + 2500
        setJumps((j) => [{ ...e.jump, id: e.result_id, saved: false }, ...j])
      }
      if (e.type === 'rejected') { s.step = null; s.hold = 0; setNotice(e.reason) }
    }
    if (s.step != null && now > s.hold) s.step = null
    setStatus({ state: msg.state, body: msg.state !== 'no_body', step: s.step ?? (msg.state === 'ready' ? 0 : msg.state === 'airborne' ? 2 : msg.state === 'no_body' ? -1 : 1) })
  }

  const loop = (s) => {
    const v = video.current
    const hasCb = 'requestVideoFrameCallback' in v
    let lastMedia = -1
    const tick = (now, meta) => {
      if (s.dead) return
      const media = meta?.mediaTime ?? v.currentTime
      if (media !== lastMedia && v.videoWidth) {
        lastMedia = media
        // capture time of the frame when the browser provides it
        const t = (meta?.captureTime ?? meta?.expectedDisplayTime ?? now) / 1000
        const res = s.landmarker.detectForVideo(v, performance.now())
        const lm = res.landmarks[0]?.map((p) => [p.x, p.y, p.visibility ?? 0]) ?? null
        drawSkeleton(canvas.current, lm, v.videoWidth, v.videoHeight)
        if (s.ws.readyState === WebSocket.OPEN && s.waiting < 60) {
          s.waiting++
          s.ws.send(JSON.stringify({ t, w: v.videoWidth, h: v.videoHeight, lm }))
        }
        s.times.push(t)
        if (s.times.length > 30) s.times.shift()
        if (s.times.length === 30 && (s.count = (s.count ?? 0) + 1) % 10 === 0) {
          setFps((f) => ({ ...f, processing: 29 / (s.times[29] - s.times[0]) }))
        }
      }
      if (hasCb) v.requestVideoFrameCallback(tick)
      else requestAnimationFrame(tick)
    }
    if (hasCb) v.requestVideoFrameCallback(tick)
    else requestAnimationFrame(tick)
  }

  const save = async (jump) => {
    try {
      await api.post('/api/results', { source: 'live', result_id: jump.id })
      setJumps((all) => all.map((j) => (j.id === jump.id ? { ...j, saved: true } : j)))
    } catch (e) { setError(e.message) }
  }

  const on = phase === 'on'
  const last = jumps[0]
  const badge = !on ? ['CAMERA OFF', 'bg-raised text-mute']
    : status.step === -1 ? ['SEARCHING FOR BODY', 'bg-raised text-white']
    : status.state === 'calibrating' && status.step === 1 ? ['STAND STILL · CALIBRATING', 'bg-warn text-ink']
    : [STEPS[status.step], status.step === 2 ? 'bg-volt text-ink' : 'bg-good text-ink']
  const cells = [
    ['Live status', on ? 'ON AIR' : phase === 'starting' ? 'STARTING' : 'OFF'],
    ['Camera FPS', fps.camera ? Math.round(fps.camera) : '—'],
    ['Processing FPS', on && fps.processing ? Math.round(fps.processing) : '—'],
    ['Pose detection', on ? 'ACTIVE' : '—'],
    ['Body tracking', on ? (status.body ? 'LOCKED' : 'NO BODY') : '—'],
    ['Jump detection', on ? (status.state === 'ready' ? 'ARMED' : status.state === 'airborne' ? 'IN FLIGHT' : 'WAITING') : '—'],
  ]

  return (
    <div className="space-y-5">
      <h1 className="h1">Live Camera</h1>
      {error && <Alert>{error}</Alert>}
      {notice && <Alert tone="warn">{notice}</Alert>}
      {on && fps.processing && fps.processing < 24 && <Alert tone="warn">This device processes only {Math.round(fps.processing)} frames per second, so the result is coarse (±{Math.round(1000 / fps.processing)} ms). Try the fast model, or for precision record a video and use Jump Test.</Alert>}

      <div className="flex flex-wrap items-center gap-3">
        {phase === 'off'
          ? <button className="btn btn-primary" onClick={() => start()}>Start Camera</button>
          : <button className="btn" onClick={stop}>Stop Camera</button>}
        {devices.length > 0 && (
          <select className="field w-auto max-w-full" aria-label="Camera" value={deviceId}
            onChange={(e) => { setDeviceId(e.target.value); if (phase !== 'off') start(e.target.value) }}>
            {devices.map((d, i) => <option key={d.deviceId} value={d.deviceId}>{d.label || `Camera ${i + 1}`}</option>)}
          </select>
        )}
        <select className="field w-auto" aria-label="Pose model" value={model}
          onChange={(e) => { setModel(e.target.value); if (phase !== 'off') start(deviceId, e.target.value) }}>
          <option value="full">Accurate model</option>
          <option value="lite">Fast model (slower devices)</option>
        </select>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="accent-volt" checked={mirror} onChange={(e) => setMirror(e.target.checked)} />Mirror</label>
      </div>

      <div className="grid gap-5 lg:grid-cols-[1.6fr_1fr]">
        <div className="space-y-3">
          <div className="relative overflow-hidden rounded-2xl border border-line bg-black">
            <div style={{ transform: mirror ? 'scaleX(-1)' : 'none' }} className={`relative ${phase === 'off' ? 'aspect-video' : ''}`}>
              <video ref={video} playsInline muted className="block w-full" />
              <canvas ref={canvas} className="pointer-events-none absolute inset-0 h-full w-full" />
            </div>
            {phase !== 'on' && <div className="absolute inset-0 grid place-items-center px-6 text-center text-sm text-mute">{phase === 'starting' ? 'Allow camera access, then wait while the pose model loads…' : 'The video stays on this device. Only body-point coordinates are sent to the server.'}</div>}
            <span aria-live="polite" className={`absolute left-3 top-3 rounded-full px-3 py-1.5 text-xs font-bold tracking-wider ${badge[1]}`}>{badge[0]}</span>
          </div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {cells.map(([k, v]) => <div key={k} className="rounded-xl border border-line bg-panel px-3 py-2"><div className="label">{k}</div><div className="num mt-1 text-xl">{v}</div></div>)}
          </div>
        </div>

        <div className="space-y-4">
          <div className="card text-center">
            <div className="label">Air time</div>
            <div className="num mt-2 text-8xl text-volt">{fmtMs(last?.air_time_ms)}</div>
            <div className="text-sm text-mute">{last ? `ms · about ${fmtCm(last.height_cm)} cm` : 'Stand 2–4 m away, whole body in view, stand still, then jump'}</div>
          </div>
          {!user && jumps.length > 0 && <SignInNote what="save results" />}
          {jumps.map((j, i) => (
            <ResultCard key={j.id} jump={j} type="live" title={`Jump ${jumps.length - i}`}>
              <button className="btn btn-primary" disabled={!user || j.saved} onClick={() => save(j)}>{j.saved ? 'Saved ✓' : 'Save Result'}</button>
            </ResultCard>
          ))}
          <HeightNote />
        </div>
      </div>
    </div>
  )
}
