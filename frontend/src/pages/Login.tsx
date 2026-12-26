import { useEffect, useState, type FormEvent } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { api, errorMessage, type DemoAccountsOut } from '../lib/client'
import { Icon } from '../components/Icons'
import { Badge } from '../components/ui'

type Mode = 'login' | 'register'

export function LoginPage() {
  const { user, loading, login, register } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [mode, setMode] = useState<Mode>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [demo, setDemo] = useState<DemoAccountsOut | null>(null)
  const [demoError, setDemoError] = useState(false)

  const from = (location.state as { from?: { pathname?: string } } | null)?.from?.pathname || '/'

  useEffect(() => {
    let active = true
    api
      .get<DemoAccountsOut>('/api/demo/accounts', undefined)
      .then((data) => {
        if (active) setDemo(data)
      })
      .catch(() => {
        if (active) setDemoError(true)
      })
    return () => {
      active = false
    }
  }, [])

  if (!loading && user) return <Navigate to={from} replace />

  const fillDemo = (account: { email: string; password: string }) => {
    setMode('login')
    setEmail(account.email)
    setPassword(account.password)
    setError(null)
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setError(null)
    if (mode === 'register' && name.trim().length < 2) {
      setError('Enter your name (at least 2 characters).')
      return
    }
    if (mode === 'register' && (password.length < 8 || !/[A-Za-z]/.test(password) || !/\d/.test(password))) {
      setError('Password must be at least 8 characters and include a letter and a number.')
      return
    }
    setBusy(true)
    try {
      if (mode === 'login') await login(email.trim(), password)
      else await register({ name: name.trim(), email: email.trim(), password })
      navigate(from, { replace: true })
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login-page">
      <section className="login-hero">
        <div className="login-brand">
          <span className="brand-mark">
            <Icon name="shield" size={24} />
          </span>
          <div>
            <div className="brand-name">ROADGUARD<span>AI</span></div>
            <div className="brand-tag">Prevent. Protect. Rescue.</div>
          </div>
        </div>
        <div className="login-hero-copy">
          <p className="eyebrow">Camera-independent road safety</p>
          <h1>
            Every ride leaves a signal.
            <br />
            We listen <em>before</em> it becomes a statistic.
          </h1>
          <p className="login-lead">
            Most road-safety technology watches roads with cameras. ROADGUARD AI starts with the people already on them:
            their reports, their near-misses and the sensors in their pockets.
          </p>
          <div className="pillar-grid">
            <div className="pillar">
              <span className="pillar-num">01</span>
              <h3>Prevent</h3>
              <p>Explainable 0–100 risk index and hotspot maps built from hazards, near-misses, incidents and road context.</p>
            </div>
            <div className="pillar">
              <span className="pillar-num">02</span>
              <h3>Protect</h3>
              <p>Smartphone accelerometer + gyroscope windows fused into false-alarm-aware alerts, with human confirmation.</p>
            </div>
            <div className="pillar">
              <span className="pillar-num">03</span>
              <h3>Rescue</h3>
              <p>Confirmed-incident workflow with simulated dispatch and emergency-contact notifications. Real emergencies: call 112.</p>
            </div>
          </div>
        </div>
        <div className="login-hero-foot">
          <Badge tone="sim">Synthetic demo data</Badge>
          <span>No real crash, device or dispatch data is used.</span>
        </div>
      </section>

      <section className="login-panel">
        <div className="login-card">
          <div className="login-card-head">
            <h2>{mode === 'login' ? 'Welcome back' : 'Create your account'}</h2>
            <p className="muted">
              {mode === 'login'
                ? 'Sign in to your road-safety workspace.'
                : 'New accounts start with sensor consent and location permission turned off — you stay in control.'}
            </p>
          </div>

          <div className="seg" role="tablist" aria-label="Authentication mode">
            <button type="button" role="tab" aria-selected={mode === 'login'} className={mode === 'login' ? 'active' : ''} onClick={() => { setMode('login'); setError(null) }}>
              Sign in
            </button>
            <button type="button" role="tab" aria-selected={mode === 'register'} className={mode === 'register' ? 'active' : ''} onClick={() => { setMode('register'); setError(null) }}>
              Create account
            </button>
          </div>

          <form className="stack" onSubmit={submit} noValidate>
            {mode === 'register' && (
              <label className="field">
                <span>Full name</span>
                <input className="input" type="text" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Ananya Rider" required />
              </label>
            )}
            <label className="field">
              <span>Email</span>
              <input className="input" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" required />
            </label>
            <label className="field">
              <span>Password</span>
              <input
                className="input"
                type="password"
                autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={mode === 'login' ? 'Your password' : 'At least 8 characters, letter + number'}
                required
              />
            </label>
            {error && (
              <div className="form-error" role="alert">
                <Icon name="alert" size={16} />
                <span>{error}</span>
              </div>
            )}
            <button type="submit" className="btn btn-primary btn-lg btn-block" disabled={busy}>
              {busy ? <span className="btn-spinner" aria-hidden="true" /> : <Icon name={mode === 'login' ? 'logout' : 'plus'} size={17} />}
              <span>{busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}</span>
            </button>
          </form>

          <div className="demo-accounts">
            <div className="demo-accounts-head">
              <div>
                <strong>Hackathon demo accounts</strong>
                <span className="muted small">Tap to fill credentials</span>
              </div>
              <Badge tone="sim">Local only</Badge>
            </div>
            {demoError && <p className="muted small">Demo accounts are unavailable on this deployment.</p>}
            {demo?.accounts.map((account) => (
              <button key={account.email} type="button" className="demo-account" onClick={() => fillDemo(account)}>
                <span className="demo-account-main">
                  <strong>{account.name}</strong>
                  <span>{account.email}</span>
                </span>
                <span className="demo-account-side">
                  <Badge tone={account.role === 'admin' ? 'info' : 'neutral'}>{account.role}</Badge>
                </span>
                <span className="demo-account-label">{account.label}</span>
              </button>
            ))}
            {demo && <p className="demo-notice">{demo.notice}</p>}
          </div>
        </div>
      </section>
    </div>
  )
}
