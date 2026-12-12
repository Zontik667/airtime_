import { useCallback, useEffect, useState } from 'react'
import { useAuth } from '../App.jsx'
import { api, localDay } from '../services/api'
import { Alert, SignInNote } from '../components/ui.jsx'

export default function Coach() {
  const { user } = useAuth()
  const [info, setInfo] = useState(null)
  const [chat, setChat] = useState([])
  const [text, setText] = useState('')
  const [trainings, setTrainings] = useState([])
  const [entry, setEntry] = useState(() => ({ training_date: localDay(new Date()), description: '' }))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    const [c, t] = await Promise.all([api.get('/api/coach'), api.get('/api/trainings')])
    setInfo(c); setTrainings(t)
  }, [])
  useEffect(() => { if (user) load().catch((e) => setError(e.message)) }, [user, load])

  if (user === undefined) return <p className="text-mute">Loading…</p>

  const act = async (fn) => { setError(''); try { await fn() } catch (e) { setError(e.message) } }
  const send = (e) => {
    e.preventDefault()
    const q = text.trim()
    if (!q || busy) return
    setBusy(true)
    act(async () => {
      const history = chat.slice(-6).map((m) => ({ role: m.me ? 'user' : 'assistant', text: m.text }))
      const r = await api.post('/api/coach/chat', { message: q, history })
      setChat((c) => [...c, { me: true, text: q }, { text: r.reply, provider: r.provider }])
      setText('')
    }).finally(() => setBusy(false))
  }
  const addTraining = (e) => {
    e.preventDefault()
    act(async () => { await api.post('/api/trainings', entry); setEntry({ ...entry, description: '' }); await load() })
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="h1">AI Coach</h1>
        {info?.is_ai
          ? <span className="rounded-full border border-good/50 px-3 py-1 text-xs font-semibold text-good">AI CONNECTED</span>
          : <span className="rounded-full border border-warn/50 px-3 py-1 text-xs font-semibold text-warn">NO AI CONNECTED</span>}
      </div>
      {info?.is_ai
        ? <Alert tone="info">Answers come from a language model that sees your saved jumps and training log. It cannot see your videos, so it does not judge technique. Jump height is a flight-time estimate, and this is not medical advice. Your statistics and training notes are sent to the AI service to answer.</Alert>
        : <Alert tone="info">The chat below does not understand questions yet. It returns a fixed summary calculated from your saved jumps. To connect an AI, set COACH_API_KEY in the server .env file.</Alert>}
      {!user ? <SignInNote what="use the coach section" /> : (
        <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
          <div className="card flex flex-col">
            <div className="max-h-[50vh] min-h-64 flex-1 space-y-3 overflow-y-auto" aria-live="polite">
              {chat.length === 0 && <p className="text-sm text-mute">Ask about your progress, recovery or training.</p>}
              {chat.map((m, i) => (
                <div key={i} className={`max-w-[85%] whitespace-pre-line rounded-2xl px-4 py-3 text-sm ${m.me ? 'ml-auto bg-volt text-ink' : 'bg-raised'}`}>
                  {!m.me && <div className="label mb-1">{m.provider}</div>}{m.text}
                </div>
              ))}
            </div>
            <form onSubmit={send} className="mt-4 flex gap-2">
              <input className="field" value={text} maxLength={1000} onChange={(e) => setText(e.target.value)} placeholder="How is my jump changing?" aria-label="Question" />
              <button className="btn btn-primary" disabled={busy || !text.trim()}>Send</button>
            </form>
            {error && <div className="mt-3"><Alert>{error}</Alert></div>}
          </div>
          <div className="space-y-5">
            <div className="card">
              <div className="label">General guidance</div>
              <ul className="mt-3 list-disc space-y-2 pl-4 text-sm">{info?.recommendations.map((t) => <li key={t}>{t}</li>)}</ul>
              <div className="label mt-5">Safety and recovery</div>
              <ul className="mt-3 list-disc space-y-2 pl-4 text-sm text-mute">{info?.safety.map((t) => <li key={t}>{t}</li>)}</ul>
              <p className="mt-3 text-xs text-mute">No training plan guarantees a higher jump.</p>
            </div>
            <div className="card">
              <div className="label">Training log</div>
              <form onSubmit={addTraining} className="mt-3 space-y-2">
                <input type="date" required className="field" aria-label="Training date" value={entry.training_date} onChange={(e) => setEntry({ ...entry, training_date: e.target.value })} />
                <textarea required className="field" rows="2" maxLength={1000} placeholder="What did you train?" aria-label="Description" value={entry.description} onChange={(e) => setEntry({ ...entry, description: e.target.value })} />
                <button className="btn btn-sm">Add session</button>
              </form>
              <ul className="mt-3 divide-y divide-line text-sm">
                {trainings.map((t) => (
                  <li key={t.id} className="flex gap-3 py-2">
                    <span className="shrink-0 text-mute">{t.training_date}</span><span className="min-w-0 break-words">{t.description}</span>
                    <button className="ml-auto text-xs text-bad" onClick={() => act(async () => { await api.del(`/api/trainings/${t.id}`); await load() })}>Delete</button>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
