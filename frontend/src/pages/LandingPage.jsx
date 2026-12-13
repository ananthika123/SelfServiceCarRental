import {
  Camera,
  CarFront,
  CheckCircle2,
  CreditCard,
  KeyRound,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { AppLayout } from '../components/AppLayout'
import { useRental } from '../context/useRental'

export function LandingPage() {
  const { user } = useRental()

  return (
    <AppLayout
      title="Self-Service Airport Pickup & Return"
      subtitle="Skip the 40-minute rental counter queue with digital key unlock, four-side vehicle inspection, and instant return settlement."
    >
      <div className="stack-lg">
        <section
          className="card"
          style={{
            background: 'linear-gradient(135deg, var(--navy-900) 0%, var(--navy-800) 100%)',
            color: '#fff',
            border: 'none',
          }}
        >
          <div className="row-between" style={{ gap: 24, flexWrap: 'wrap' }}>
            <div style={{ maxWidth: 640 }}>
              <span
                className="badge"
                style={{
                  background: 'rgba(59, 130, 246, 0.25)',
                  color: '#bfdbfe',
                  marginBottom: 12,
                }}
              >
                FleetPass Self-Service Ecosystem
              </span>
              <h2 style={{ margin: '0 0 10px', fontSize: 28, lineHeight: 1.2 }}>
                From Landing to Driving in Under 3 Minutes
              </h2>
              <p style={{ margin: '0 0 20px', color: 'rgba(255,255,255,0.82)' }}>
                Verify your driving licence online, locate your parking bay, unlock via
                single-use digital key, record 4-side baseline photos, and receive an
                automated visual difference report + instant deposit release workflow.
              </p>
              <div className="row-gap">
                <Link to="/vehicles" className="btn btn-primary">
                  <CarFront size={16} /> Browse Fleet
                </Link>
                <Link
                  to="/licence"
                  className="btn btn-secondary"
                  style={{ background: 'rgba(255,255,255,0.12)', color: '#fff', borderColor: 'rgba(255,255,255,0.2)' }}
                >
                  <ShieldCheck size={16} /> Verify Driving Licence
                </Link>
                {!user && (
                  <Link to="/login" className="btn btn-secondary">
                    Sign In / Register
                  </Link>
                )}
              </div>
            </div>
          </div>
        </section>

        <section className="grid-4">
          <article className="card stack-sm">
            <ShieldCheck size={22} color="var(--blue-600)" />
            <h3 style={{ margin: 0, fontSize: 16, color: 'var(--navy-900)' }}>
              1. Digital Licence Check
            </h3>
            <p style={{ margin: 0, fontSize: 13, color: 'var(--slate-600)' }}>
              Upload licence photos with masked storage and simulated verification.
            </p>
          </article>
          <article className="card stack-sm">
            <KeyRound size={22} color="var(--blue-600)" />
            <h3 style={{ margin: 0, fontSize: 16, color: 'var(--navy-900)' }}>
              2. Bay Finder &amp; Unlock
            </h3>
            <p style={{ margin: 0, fontSize: 13, color: 'var(--slate-600)' }}>
              Single-use expiring unlock token dispatched via simulated smart-lock adapter.
            </p>
          </article>
          <article className="card stack-sm">
            <Camera size={22} color="var(--blue-600)" />
            <h3 style={{ margin: 0, fontSize: 16, color: 'var(--navy-900)' }}>
              3. Four-Side Photo Inspection
            </h3>
            <p style={{ margin: 0, fontSize: 13, color: 'var(--slate-600)' }}>
              Pickup vs. return visual difference assessment routed for human approval.
            </p>
          </article>
          <article className="card stack-sm">
            <CreditCard size={22} color="var(--blue-600)" />
            <h3 style={{ margin: 0, fontSize: 16, color: 'var(--navy-900)' }}>
              4. Receipt &amp; Deposit
            </h3>
            <p style={{ margin: 0, fontSize: 13, color: 'var(--slate-600)' }}>
              Instant return receipt with transparent deposit release tracking.
            </p>
          </article>
        </section>

        <section className="card row-between">
          <div className="row-gap">
            <Sparkles size={18} color="var(--blue-600)" />
            <span style={{ fontSize: 14, color: 'var(--slate-700)' }}>
              Ready to start your active trip workflow?
            </span>
          </div>
          <Link to="/bookings" className="btn btn-navy btn-sm">
            <CheckCircle2 size={15} /> Go to My Bookings
          </Link>
        </section>
      </div>
    </AppLayout>
  )
}
