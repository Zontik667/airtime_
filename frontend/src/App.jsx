import { createContext, lazy, Suspense, useContext, useEffect, useState } from 'react'
import { Link, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { api } from './services/api'
import Dashboard from './pages/Dashboard.jsx'
import JumpTest from './pages/JumpTest.jsx'
import Coach from './pages/Coach.jsx'
import Profile from './pages/Profile.jsx'

const LiveCamera = lazy(() => import('./pages/LiveCamera.jsx'))
const Progress = lazy(() => import('./pages/Progress.jsx'))

const Auth = createContext(null)
export const useAuth = () => useContext(Auth)

const NAV = [['/', 'Dashboard'], ['/test', 'Jump Test'], ['/live', 'Live Camera'],
  ['/coach', 'AI Coach'], ['/progress', 'Progress'], ['/profile', 'Profile']]

export default function App() {
  const [user, setUser] = useState(undefined) // undefined = loading
  const [offline, setOffline] = useState(false)
  const { pathname } = useLocation()
  useEffect(() => {
    api.get('/api/auth/me').then((d) => setUser(d.user)).catch(() => { setUser(null); setOffline(true) })
  }, [])
  useEffect(() => { window.scrollTo(0, 0) }, [pathname])

  return (
    <Auth.Provider value={{ user, setUser }}>
      <header className="sticky top-0 z-20 border-b border-line bg-ink/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-8 px-4">
          <Link to="/" className="flex items-center gap-2 py-4 font-display text-xl font-bold tracking-wider">
            <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true"><path d="M3 18 Q11 -10 19 18" fill="none" stroke="#29a8ff" strokeWidth="2.5" strokeLinecap="round" /><path d="M2 20h18" stroke="#fff" strokeWidth="2" strokeLinecap="round" /></svg>
            AIRTIME <span className="text-volt">ANALYZER</span>
          </Link>
          <nav className="-mx-4 flex w-screen gap-1 overflow-x-auto px-4 sm:mx-0 sm:ml-auto sm:w-auto sm:px-0">
            {NAV.map(([to, name]) => (
              <NavLink key={to} to={to} end className={({ isActive }) =>
                `whitespace-nowrap border-b-2 px-3 py-3 text-sm font-medium sm:py-5 ${isActive ? 'border-volt text-white' : 'border-transparent text-mute hover:text-white'}`}>
                {name}
              </NavLink>
            ))}
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-8">
        {offline && <p className="mb-4 text-sm text-bad">The server is not reachable. Start the backend and reload.</p>}
        <Suspense fallback={<p className="text-mute">Loading…</p>}>
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/test" element={<JumpTest />} />
            <Route path="/live" element={<LiveCamera />} />
            <Route path="/coach" element={<Coach />} />
            <Route path="/progress" element={<Progress />} />
            <Route path="/profile" element={<Profile />} />
            <Route path="*" element={<p>Page not found. <Link className="text-volt" to="/">Go to the dashboard</Link></p>} />
          </Routes>
        </Suspense>
      </main>
    </Auth.Provider>
  )
}
