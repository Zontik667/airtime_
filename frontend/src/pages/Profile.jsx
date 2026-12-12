import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../App.jsx'
import { api } from '../services/api'
import { Alert } from '../components/ui.jsx'

export default function Profile() {
  const { user, setUser } = useAuth()
  const navigate = useNavigate()
  const [mode, setMode] = useState('register')
  const [form, setForm] = useState({ username: '', email: '', password: '' })
  const [password, setPassword] = useState('')
  const [msg, setMsg] = useState(null)

  const act = async (fn) => { setMsg(null); try { await fn() } catch (e) { setMsg(['bad', e.message]) } }
  const submit = (e) => {
    e.preventDefault()
    act(async () => {
      const body = mode === 'register' ? form : { email: form.email, password: form.password }
      setUser(await api.post(`/api/auth/${mode}`, body))
      if (window.history.state?.idx > 0) navigate(-1)
    })
  }
  const field = (name, label, type, extra) => (
    <label className="block"><span className="label">{label}</span>
      <input className="field mt-1.5" type={type} required value={form[name]} onChange={(e) => setForm({ ...form, [name]: e.target.value })} {...extra} />
    </label>
  )

  if (user === undefined) return <p className="text-mute">Loading…</p>

  return (
    <div className="mx-auto max-w-md space-y-5">
      <h1 className="h1">Profile</h1>
      {msg && <Alert tone={msg[0]}>{msg[1]}</Alert>}
      {!user ? (
        <form onSubmit={submit} className="card space-y-4">
          <div className="flex gap-2">
            {[['register', 'Create profile'], ['login', 'Sign in']].map(([m, t]) => (
              <button type="button" key={m} className={`btn btn-sm ${mode === m ? 'btn-primary' : ''}`} onClick={() => { setMode(m); setMsg(null) }}>{t}</button>
            ))}
          </div>
          {mode === 'register' && field('username', 'Username', 'text', { minLength: 2, maxLength: 40, autoComplete: 'username' })}
          {field('email', 'Email', 'email', { autoComplete: 'email' })}
          {field('password', 'Password', 'password', { minLength: mode === 'register' ? 8 : 1, autoComplete: mode === 'register' ? 'new-password' : 'current-password' })}
          <button className="btn btn-primary w-full">{mode === 'register' ? 'Create profile' : 'Sign in'}</button>
        </form>
      ) : (
        <>
          <div className="card">
            <div className="font-display text-3xl font-bold">{user.username}</div>
            <div className="text-sm text-mute">{user.email}</div>
            <button className="btn mt-4" onClick={() => act(async () => { await api.post('/api/auth/logout'); setUser(null) })}>Sign out</button>
          </div>
          <div className="card space-y-3">
            <div className="label">Your data</div>
            <p className="text-sm text-mute">Delete every stored video. Your measurements stay.</p>
            <button className="btn btn-danger" onClick={() => window.confirm('Delete all stored videos?') && act(async () => {
              const r = await api.del('/api/videos-saved'); setMsg(['info', `Deleted ${r.deleted} video(s).`])
            })}>Delete my videos</button>
          </div>
          <form className="card space-y-3" onSubmit={(e) => { e.preventDefault(); window.confirm('Delete your account and all data? This cannot be undone.') && act(async () => { await api.del('/api/account', { password }); setUser(null); setPassword('') }) }}>
            <div className="label">Delete account</div>
            <p className="text-sm text-mute">Removes your profile, results, training log and videos.</p>
            <input className="field" type="password" required placeholder="Your password" aria-label="Password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
            <button className="btn btn-danger">Delete account and all data</button>
          </form>
        </>
      )}
    </div>
  )
}
