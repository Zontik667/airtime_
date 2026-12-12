import { useCallback, useEffect, useRef, useState } from 'react'
import { useAuth } from '../App.jsx'
import { api } from '../services/api'
import { Alert, HeightNote, ResultCard, SignInNote } from '../components/ui.jsx'
import VideoPlayer from '../components/VideoPlayer.jsx'

const KEY = 'airtime-job'
const store = {
  get: () => { try { return sessionStorage.getItem(KEY) } catch { return null } },
  set: (v) => { try { v ? sessionStorage.setItem(KEY, v) : sessionStorage.removeItem(KEY) } catch { /* private mode */ } },
}

export default function JumpTest() {
  const { user } = useAuth()
  const [jobId, setJobId] = useState(store.get)
  const [job, setJob] = useState(null)
  const [fpsMode, setFpsMode] = useState('')
  const [custom, setCustom] = useState('')
  const [upload, setUpload] = useState(null)
  const [error, setError] = useState('')
  const [version, setVersion] = useState(0)
  const [manual, setManual] = useState({})
  const [manualJump, setManualJump] = useState(null)
  const [keep, setKeep] = useState(false)
  const [saved, setSaved] = useState({})
  const player = useRef(null)
  const captureFps = fpsMode === 'custom' ? Number(custom) || null : Number(fpsMode) || null

  const reset = useCallback(() => {
    store.set(null); setJobId(null); setJob(null); setManual({}); setManualJump(null); setSaved({}); setError('')
  }, [])

  useEffect(() => {
    if (!jobId) return
    let stop = false, timer
    const poll = async () => {
      try {
        const data = await api.get(`/api/videos/${jobId}`)
        if (stop) return
        setJob(data)
        if (data.status === 'queued' || data.status === 'processing') timer = setTimeout(poll, 800)
      } catch (e) {
        if (stop) return
        if (e.status === 404) reset()
        setError(e.message)
      }
    }
    poll()
    return () => { stop = true; clearTimeout(timer) }
  }, [jobId, version, reset])

  const start = async (file) => {
    if (!file) return
    reset()
    if (!/\.(mp4|mov|avi)$/i.test(file.name)) return setError('Unsupported format. Choose an MP4, MOV or AVI file.')
    setUpload(0)
    try {
      const { id } = await api.upload(file, captureFps, setUpload)
      store.set(id); setJobId(id)
    } catch (e) { setError(e.message) }
    setUpload(null)
  }

  const act = async (fn) => {
    setError('')
    try { await fn() } catch (e) { setError(e.message) }
  }
  const reanalyze = () => act(async () => {
    await api.post(`/api/videos/${jobId}/reanalyze`, { capture_fps: captureFps })
    setJob(null); setManual({}); setManualJump(null); setSaved({}); setVersion((v) => v + 1)
  })
  const recalc = () => act(async () => {
    setManualJump(await api.post(`/api/videos/${jobId}/manual`, { takeoff_frame: manual.takeoff, landing_frame: manual.landing }))
    setSaved((s) => ({ ...s, manual: false }))
  })
  const save = (key, body) => act(async () => {
    await api.post('/api/results', { source: 'video', job_id: jobId, keep_video: keep, ...body })
    setSaved((s) => ({ ...s, [key]: true }))
  })
  const pickPerson = (id) => act(async () => {
    const r = await api.post(`/api/videos/${jobId}/person`, { person_id: id })
    setJob((j) => ({ ...j, result: r.result }))
    setManual({}); setManualJump(null); setSaved({})
  })
  const discard = () => act(async () => { await api.del(`/api/videos/${jobId}`); reset() })

  const busy = upload != null || (jobId && (!job || job.status === 'queued' || job.status === 'processing'))
  const result = job?.status === 'done' ? job.result : null
  const shown = manualJump ? [...(result?.jumps ?? []), manualJump] : result?.jumps ?? []

  const people = result?.people ?? []
  const aiPick = people.find((p) => p.ai_pick)

  const personPicker = people.length > 1 && (
    <div className="card space-y-3" aria-live="polite">
      <div>
        <div className="label">AI person finder · {people.length} people in the video</div>
        <p className="mt-1 text-sm text-mute">
          {result.selection === 'manual'
            ? 'You chose this person. Tap another box on the video or a button below to switch.'
            : result.selection === 'jump'
              ? 'The AI marked the person who jumped. If it is the wrong one, tap the right person.'
              : 'Nobody clearly jumped, so the AI marked the most prominent person. Tap the right one.'}
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        {people.map((p) => {
          const on = p.id === result.selected_person
          return (
            <button key={p.id} aria-pressed={on} onClick={() => !on && pickPerson(p.id)}
              className={`btn btn-sm ${on ? 'btn-primary' : ''}`}>
              {p.label}
              <span className="ml-2 text-xs opacity-80">
                {p.jumps ? `${p.best_height_cm.toFixed(1)} cm` : 'no jump'}{p.ai_pick ? ' · AI' : ''}
              </span>
            </button>
          )
        })}
        {result.selection === 'manual' && aiPick && aiPick.id !== result.selected_person && (
          <button className="btn btn-sm" onClick={() => pickPerson(aiPick.id)}>Back to AI choice</button>
        )}
      </div>
    </div>
  )

  const fpsSelect = (
    <label className="block text-sm">
      <span className="label">Recording speed</span>
      <div className="mt-1.5 flex gap-2">
        <select className="field" value={fpsMode} onChange={(e) => setFpsMode(e.target.value)}>
          <option value="">Normal video (use file timestamps)</option>
          <option value="120">Slow motion, filmed at 120 FPS</option>
          <option value="240">Slow motion, filmed at 240 FPS</option>
          <option value="custom">Slow motion, other FPS</option>
        </select>
        {fpsMode === 'custom' && <input className="field w-28" type="number" min="20" max="1000" placeholder="FPS" aria-label="Capture FPS" value={custom} onChange={(e) => setCustom(e.target.value)} />}
      </div>
      <span className="mt-1.5 block text-xs text-mute">Set this only if the file plays slower than real life. A wrong value gives a wrong air time.</span>
    </label>
  )

  return (
    <div className="space-y-6">
      <h1 className="h1">Jump Test</h1>
      {error && <Alert>{error}</Alert>}

      {!jobId && upload == null && (
        <div className="grid gap-5 lg:grid-cols-[1.5fr_1fr]">
          <label className="card flex min-h-64 cursor-pointer flex-col items-center justify-center border-dashed text-center hover:border-volt"
            onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); start(e.dataTransfer.files[0]) }}>
            <span className="font-display text-3xl font-bold uppercase">Drop a jump video</span>
            <span className="mt-2 text-sm text-mute">MP4, MOV or AVI · up to 300 MB · 90 s</span>
            <span className="btn btn-primary mt-5">Choose file</span>
            <input type="file" accept=".mp4,.mov,.avi,video/*" className="sr-only" onChange={(e) => start(e.target.files[0])} />
          </label>
          <div className="card space-y-5">
            {fpsSelect}
            <div>
              <div className="label">For a reliable result</div>
              <ul className="mt-2 list-disc space-y-1 pl-4 text-sm text-mute">
                <li>Camera fixed, about hip height, 2–4 m away, side or front view</li>
                <li>Whole body and feet visible, floor level clear</li>
                <li>Stand still for 1 second before jumping</li>
                <li>60 FPS or higher, good light</li>
              </ul>
            </div>
          </div>
        </div>
      )}

      {busy && (
        <div className="card" aria-live="polite">
          <div className="label">{upload != null ? 'Uploading' : 'Analyzing every frame'}</div>
          <div className="mt-3 h-2 overflow-hidden rounded-full bg-raised">
            <div className="h-full bg-volt transition-all" style={{ width: `${Math.round(100 * (upload ?? job?.progress ?? 0))}%` }} />
          </div>
          {job?.info && <p className="mt-3 text-sm text-mute">{job.info.width}×{job.info.height} · {job.info.fps} FPS{job.info.vfr ? ' (variable)' : ''} · {job.info.duration.toFixed(1)} s</p>}
        </div>
      )}

      {job?.status === 'error' && (
        <div className="space-y-3"><Alert>{job.error}</Alert><button className="btn" onClick={reset}>Choose another video</button></div>
      )}

      {result && (
        <>
          <p className="text-sm text-mute">
            {job.info.width}×{job.info.height} · file {job.info.fps} FPS{job.info.vfr ? ' (variable)' : ''} · one frame = {(1000 / result.video_fps).toFixed(2)} ms
          </p>
          {result.warnings.map((w) => <Alert key={w} tone="warn">{w}</Alert>)}
          {!job.preview && <Alert tone="warn">No browser preview could be created (ffmpeg missing). Playback may not work for this format.</Alert>}
          <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
            <div className="space-y-4">
              {personPicker}
              <VideoPlayer ref={player} src={`/api/videos/${jobId}/file?v=${version}`} result={result}
                jump={manualJump ?? result.jumps[0]} manual={manual} setManual={setManual} onRecalc={recalc}
                onPickPerson={pickPerson} />
              <div className="card space-y-4">
                {fpsSelect}
                <div className="flex flex-wrap gap-3">
                  <button className="btn" onClick={reanalyze}>Re-analyze</button>
                  <button className="btn btn-danger" onClick={discard}>Delete upload</button>
                </div>
              </div>
            </div>
            <div className="space-y-4">
              {!user && shown.length > 0 && <SignInNote what="save results" />}
              {user && shown.length > 0 && (
                <label className="flex items-start gap-3 text-sm">
                  <input type="checkbox" className="mt-1 accent-volt" checked={keep} onChange={(e) => setKeep(e.target.checked)} />
                  <span>Keep this video with my saved result<span className="block text-xs text-mute">Unticked: only the numbers are stored and the upload is deleted within about 2 hours.</span></span>
                </label>
              )}
              {shown.map((jump, i) => {
                const isManual = jump.manual
                const key = isManual ? 'manual' : i
                return (
                  <ResultCard key={`${key}-${jump.takeoff_frame}-${jump.landing_frame}`} jump={jump} type="video"
                    title={isManual ? 'Corrected by hand' : `Jump ${i + 1}`}>
                    <button className="btn btn-primary" disabled={!user || saved[key]}
                      onClick={() => save(key, isManual ? { manual: { takeoff_frame: jump.takeoff_frame, landing_frame: jump.landing_frame } } : { jump_index: i })}>
                      {saved[key] ? 'Saved ✓' : 'Save Result'}
                    </button>
                    <button className="btn" onClick={() => player.current.seek(jump.takeoff_frame)}>Takeoff frame</button>
                    <button className="btn" onClick={() => player.current.seek(jump.landing_frame)}>Landing frame</button>
                  </ResultCard>
                )
              })}
              {shown.length === 0 && <div className="card text-sm text-mute">No jump was detected automatically. You can step through the video, set takeoff and landing yourself and press Calculate.</div>}
              <HeightNote />
            </div>
          </div>
        </>
      )}
    </div>
  )
}
