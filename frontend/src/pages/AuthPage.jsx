import { CarFront, Lock, Mail, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useRental } from '../context/useRental'

export function AuthPage({ portal = 'customer' }) {
  const { login, register, enterDemoSandbox } = useRental()
  const navigate = useNavigate()
  const location = useLocation()
  const isAdminPortal = portal === 'admin'
  const redirectTo = location.state?.from || (isAdminPortal ? '/admin' : '/dashboard')

  const [mode, setMode] = useState('login')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState({})
  const [apiMessage, setApiMessage] = useState('')
  const [apiInfo, setApiInfo] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const validate = () => {
    const nextErrors = {}
    if (mode === 'register' && name.trim().length < 2) {
      nextErrors.name = 'Enter your full name (at least 2 characters).'
    }
    if (!email.trim() || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      nextErrors.email = 'Enter a valid email address.'
    }
    if (!password || password.length < 6) {
      nextErrors.password = 'Password must be at least 6 characters.'
    }
    setErrors(nextErrors)
    return Object.keys(nextErrors).length === 0
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!validate()) return
    setApiMessage('')
    setApiInfo('')
    setSubmitting(true)

    try {
      const result =
        mode === 'login'
          ? await login({ email, password })
          : await register({ name, email, password })

      if (result?.emailConfirmationRequired) {
        setApiInfo(result.message)
        setMode('login')
        return
      }

      const isPrivileged = result.role === 'admin' || result.role === 'fleet_manager'
      if (isAdminPortal && !isPrivileged) {
        setApiMessage('Admin or Fleet Manager permissions are required for the Operations Portal.')
        return
      }

      navigate(
        isPrivileged
          ? '/admin'
          : redirectTo.startsWith('/admin') || redirectTo === '/login'
            ? '/dashboard'
            : redirectTo,
        { replace: true },
      )
    } catch (err) {
      setApiMessage(err.message || 'Authentication failed.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleDemo = (demoRole) => {
    enterDemoSandbox(demoRole)
    navigate(demoRole === 'admin' ? '/admin' : '/dashboard', { replace: true })
  }

  return (
    <div className="auth-page">
      <section className="auth-hero">
        <div>
          <div className="row-gap" style={{ marginBottom: 28 }}>
            <div className="brand-mark">
              <CarFront size={22} />
            </div>
            <div>
              <div style={{ fontSize: 20, fontWeight: 700 }}>FleetPass</div>
              <div
                style={{
                  fontSize: 12,
                  color: 'rgba(255,255,255,0.65)',
                  letterSpacing: '0.06em',
                  textTransform: 'uppercase',
                }}
              >
                {isAdminPortal ? 'Admin Operations Portal' : 'Self-Service Car Rental'}
              </div>
            </div>
          </div>

          <h1
            style={{
              fontSize: 38,
              lineHeight: 1.15,
              letterSpacing: '-0.03em',
              margin: '0 0 16px',
            }}
          >
            {isAdminPortal
              ? 'Fleet control, damage reviews & deposit settlements.'
              : 'Contactless keys. Verified four-side inspections.'}
          </h1>
          <p
            style={{
              fontSize: 16,
              color: 'rgba(255,255,255,0.78)',
              maxWidth: 460,
              margin: 0,
            }}
          >
            {isAdminPortal
              ? 'Dedicated operations workspace for fleet readiness, AI damage verification, unlock audit trails, and deposit approvals.'
              : 'Pick up and return your rental vehicle in minutes with digital car unlocking, four-side exterior checks, and instant digital receipts.'}
          </p>
        </div>

        <div className="auth-hero-image">
          <img
            src="/vehicles/sedan-silver.jpg"
            alt="Executive fleet vehicle in studio"
          />
        </div>

        <div
          className="row-gap"
          style={{ fontSize: 13, color: 'rgba(255,255,255,0.75)' }}
        >
          <ShieldCheck size={17} color="#60a5fa" />
          <span>Protected session security &amp; verified inspection records</span>
        </div>
      </section>

      <section className="auth-form-panel">
        <div className="auth-card">
          {!isAdminPortal && (
            <div className="tab-switch">
              <button
                type="button"
                className={`tab-btn ${mode === 'login' ? 'active' : ''}`}
                onClick={() => {
                  setMode('login')
                  setErrors({})
                  setApiMessage('')
                }}
              >
                Sign In
              </button>
              <button
                type="button"
                className={`tab-btn ${mode === 'register' ? 'active' : ''}`}
                onClick={() => {
                  setMode('register')
                  setErrors({})
                  setApiMessage('')
                }}
              >
                Create Account
              </button>
            </div>
          )}

          <h2
            style={{
              margin: '0 0 6px',
              fontSize: 22,
              color: 'var(--navy-900)',
            }}
          >
            {isAdminPortal
              ? 'Admin Portal Sign In'
              : mode === 'login'
                ? 'Sign in to FleetPass'
                : 'Create your FleetPass account'}
          </h2>
          <p
            style={{
              margin: '0 0 20px',
              fontSize: 13,
              color: 'var(--slate-500)',
            }}
          >
            {isAdminPortal
              ? 'Authorized Fleet Managers & Administrators only.'
              : mode === 'login'
                ? 'Access your bookings, digital car key, and inspection receipts.'
                : 'Register once for fast self-service pickup and return.'}
          </p>

          {apiMessage && (
            <div className="alert-error" style={{ marginBottom: 14 }}>
              {apiMessage}
            </div>
          )}
          {apiInfo && (
            <div className="alert-info" style={{ marginBottom: 14 }}>
              {apiInfo}
            </div>
          )}

          <form onSubmit={handleSubmit} className="stack-md" noValidate>
            {mode === 'register' && (
              <div className="field">
                <label htmlFor="auth-name">Full Name</label>
                <input
                  id="auth-name"
                  type="text"
                  className="input"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Alex Morgan"
                />
                {errors.name && (
                  <span className="field-error">{errors.name}</span>
                )}
              </div>
            )}

            <div className="field">
              <label htmlFor="auth-email">
                <span className="row-gap" style={{ gap: 6 }}>
                  <Mail size={14} /> Email Address
                </span>
              </label>
              <input
                id="auth-email"
                type="email"
                className="input"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
              />
              {errors.email && (
                <span className="field-error">{errors.email}</span>
              )}
            </div>

            <div className="field">
              <label htmlFor="auth-password">
                <span className="row-gap" style={{ gap: 6 }}>
                  <Lock size={14} /> Password
                </span>
              </label>
              <input
                id="auth-password"
                type="password"
                className="input"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="At least 6 characters"
              />
              {errors.password && (
                <span className="field-error">{errors.password}</span>
              )}
            </div>

            <button
              type="submit"
              className="btn btn-primary"
              style={{ width: '100%' }}
              disabled={submitting}
            >
              {submitting
                ? 'Signing in...'
                : isAdminPortal
                  ? 'Sign In to Admin Portal'
                  : mode === 'login'
                    ? 'Sign In'
                    : 'Create Account'}
            </button>
          </form>

          <div style={{ marginTop: 12, textAlign: 'center', fontSize: 12 }}>
            {isAdminPortal ? (
              <Link to="/login" style={{ color: 'var(--blue-600)', fontWeight: 600 }}>
                Switch to Customer Sign In
              </Link>
            ) : (
              <Link to="/admin/login" style={{ color: 'var(--slate-500)', fontWeight: 600 }}>
                Fleet Operations &amp; Admin Portal →
              </Link>
            )}
          </div>

          <div
            style={{
              marginTop: 22,
              paddingTop: 18,
              borderTop: '1px solid var(--slate-200)',
            }}
            className="stack-sm"
          >
            <div
              style={{
                fontSize: 11,
                fontWeight: 700,
                color: 'var(--slate-500)',
                textTransform: 'uppercase',
                letterSpacing: '0.05em',
              }}
            >
              Offline Demo Sandbox (Local Mock Data Only)
            </div>
            <div className="grid-2" style={{ gap: 10 }}>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => handleDemo('customer')}
              >
                Sandbox Customer
              </button>
              <button
                type="button"
                className="btn btn-navy btn-sm"
                onClick={() => handleDemo('admin')}
              >
                Sandbox Admin
              </button>
            </div>
          </div>
        </div>
      </section>
    </div>
  )
}
