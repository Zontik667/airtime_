import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef, useState } from 'react'
import { drawPeople, drawSkeleton } from '../services/skeleton'

// index of the last frame whose timestamp is <= t
function frameAt(times, t) {
  let lo = 0, hi = times.length - 1
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1
    if (times[mid] <= t + 0.0015) lo = mid
    else hi = mid - 1
  }
  return lo
}

export default forwardRef(function VideoPlayer({ src, result, jump, manual, setManual, onRecalc, onPickPerson }, ref) {
  const video = useRef(null)
  const canvas = useRef(null)
  const [frame, setFrame] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [rate, setRate] = useState(1)
  const [skeleton, setSkeleton] = useState(true)
  const [broken, setBroken] = useState(false)
  const [size, setSize] = useState(null)
  const { media_times: media, times, frames } = result
  const people = result.people ?? []
  const selected = result.selected_person
  const last = media.length - 1

  const seek = useCallback((i) => {
    const v = video.current
    const n = Math.min(Math.max(i, 0), last)
    v.pause()
    // aim at the middle of the frame interval so rounding never shows a neighbour
    const next = n < last ? media[n + 1] : media[n] + (media[n] - media[n - 1] || 0.03)
    v.currentTime = (media[n] + next) / 2
    setFrame(n)
  }, [media, last])
  useImperativeHandle(ref, () => ({ seek }), [seek])

  // follow playback frame by frame
  useEffect(() => {
    if (!playing) return
    const v = video.current
    let id
    const useFrameCb = 'requestVideoFrameCallback' in v
    const tick = (_, meta) => {
      setFrame(frameAt(media, meta?.mediaTime ?? v.currentTime))
      id = useFrameCb ? v.requestVideoFrameCallback(tick) : requestAnimationFrame(tick)
    }
    id = useFrameCb ? v.requestVideoFrameCallback(tick) : requestAnimationFrame(tick)
    return () => (useFrameCb ? v.cancelVideoFrameCallback(id) : cancelAnimationFrame(id))
  }, [playing, media])

  useEffect(() => {
    if (!size) return
    drawSkeleton(canvas.current, skeleton ? frames[frame] : null, size[0], size[1])
    if (people.length) drawPeople(canvas.current, people, frame, selected, size[0], size[1])
  }, [frame, skeleton, frames, size, people, selected])

  // click on a person's box in the current frame = measure that person
  const pick = (e) => {
    if (!onPickPerson || people.length < 2) return
    const r = e.currentTarget.getBoundingClientRect()
    const x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height
    const hit = people
      .filter((p) => { const b = p.boxes[frame]; return b && x >= b[0] && x <= b[2] && y >= b[1] && y <= b[3] })
      .sort((a, b) => {   // smallest box wins when boxes overlap
        const area = (p) => { const k = p.boxes[frame]; return (k[2] - k[0]) * (k[3] - k[1]) }
        return area(a) - area(b)
      })[0]
    if (hit && hit.id !== selected) onPickPerson(hit.id)
  }

  const toggle = () => {
    const v = video.current
    if (v.paused) v.play().catch(() => setBroken(true))
    else v.pause()
  }
  const events = jump ? { takeoff: jump.takeoff_frame, landing: jump.landing_frame } : {}
  const phase = jump && frame >= events.takeoff && frame < events.landing ? 'IN THE AIR'
    : jump && frame === events.landing ? 'LANDING' : null

  return (
    <div className="card p-3">
      <div className={`relative mx-auto w-fit overflow-hidden rounded-xl bg-black ${people.length > 1 ? 'cursor-pointer' : ''}`}
        onClick={pick}>
        <video ref={video} src={src} playsInline muted preload="auto" className="block max-h-[65vh] max-w-full"
          onLoadedMetadata={(e) => { e.target.playbackRate = rate; setSize([e.target.videoWidth, e.target.videoHeight]) }}
          onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onError={() => setBroken(true)}
          onSeeked={(e) => !playing && setFrame(frameAt(media, e.target.currentTime))} />
        <canvas ref={canvas} className="pointer-events-none absolute inset-0 h-full w-full" />
        {phase && <span className="absolute left-3 top-3 rounded-full bg-volt px-3 py-1 text-xs font-bold text-ink">{phase}</span>}
      </div>
      {broken && <p className="mt-2 text-sm text-warn">This browser cannot play the video. The measurements above are still valid.</p>}

      <div className="relative mt-3">
        <input type="range" min="0" max={last} value={frame} aria-label="Video position" className="w-full accent-volt"
          onChange={(e) => seek(Number(e.target.value))} />
        {Object.entries(events).map(([k, i]) => (
          <button key={k} onClick={() => seek(i)} title={`Go to ${k}`}
            className="absolute top-6 -translate-x-1/2 text-[10px] font-bold uppercase text-volt"
            style={{ left: `${(i / last) * 100}%` }}>▲ {k === 'takeoff' ? 'TO' : 'LD'}</button>
        ))}
      </div>

      <div className="mt-6 flex flex-wrap items-center gap-2">
        <button className="btn btn-sm w-20" onClick={toggle}>{playing ? 'Pause' : 'Play'}</button>
        <button className="btn btn-sm" onClick={() => seek(frame - 1)} aria-label="Previous frame">◀ frame</button>
        <button className="btn btn-sm" onClick={() => seek(frame + 1)} aria-label="Next frame">frame ▶</button>
        <select className="field w-auto py-1.5 text-xs" aria-label="Playback speed" value={rate}
          onChange={(e) => { const r = Number(e.target.value); setRate(r); video.current.playbackRate = r }}>
          {[1, 0.5, 0.25, 0.1].map((r) => <option key={r} value={r}>{r}×</option>)}
        </select>
        <label className="flex items-center gap-2 text-xs"><input type="checkbox" className="accent-volt" checked={skeleton} onChange={(e) => setSkeleton(e.target.checked)} />Skeleton</label>
        <span className="ml-auto text-xs tabular-nums text-mute">frame {frame + 1}/{last + 1} · {times[frame]?.toFixed(3)} s</span>
      </div>

      <div className="mt-4 border-t border-line pt-3">
        <div className="label">Correct by hand</div>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <button className="btn btn-sm" onClick={() => setManual((m) => ({ ...m, takeoff: frame }))}>
            Takeoff = this frame{manual.takeoff != null && ` (${times[manual.takeoff].toFixed(3)} s)`}
          </button>
          <button className="btn btn-sm" onClick={() => setManual((m) => ({ ...m, landing: frame }))}>
            Landing = this frame{manual.landing != null && ` (${times[manual.landing].toFixed(3)} s)`}
          </button>
          <button className="btn btn-sm btn-primary" disabled={manual.takeoff == null || manual.landing == null} onClick={onRecalc}>Calculate</button>
        </div>
        <p className="mt-2 text-xs text-mute">Takeoff: first frame with both feet off the floor. Landing: first frame with either foot touching it.</p>
      </div>
    </div>
  )
})
