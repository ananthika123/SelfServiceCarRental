import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ClipboardCheck,
  KeyRound,
  LockOpen,
  MapPin,
} from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { AppLayout } from '../components/AppLayout'
import { MobileUnlockPanel } from '../components/MobileUnlockPanel'
import { StatusBadge } from '../components/StatusBadge'
import { useRental } from '../context/useRental'
import {
  executeDigitalUnlockApi,
  fetchDigitalKeyStatusApi,
  fetchParkingBaysApi,
  requestDigitalKeyApi,
} from '../services/api'
import { evaluateBookingUnlockWindowIST, formatISTTime } from '../utils/datetime'

export function DigitalUnlockPage() {
  const { bookingId } = useParams()
  const {
    bookings,
    vehicles,
    accessToken,
    appMode,
    showToast,
    recordBookingUnlockEvent,
    syncFromBackend,
  } = useRental()

  const booking = bookings.find(
    (b) => b.id === bookingId || b.bookingCode === bookingId,
  )
  const vehicle = booking
    ? vehicles.find((v) => v.id === booking.vehicleId)
    : null

  const [bays, setBays] = useState([])
  const [tokenInfo, setTokenInfo] = useState(null)
  const [unlockResult, setUnlockResult] = useState(null)
  const [commands, setCommands] = useState([])
  const [simulateFailure, setSimulateFailure] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const windowCheck = useMemo(
    () => evaluateBookingUnlockWindowIST(booking),
    [booking],
  )
  const isDenied = Boolean(booking && !windowCheck.ok)
  const isAlreadyUnlocked = Boolean(booking?.isUnlocked)

  useEffect(() => {
    fetchParkingBaysApi().then(setBays).catch(() => {})
    if (appMode === 'live' && accessToken && booking?.id) {
      fetchDigitalKeyStatusApi(accessToken, booking.id)
        .then((res) => setCommands(res.commands || []))
        .catch(() => {})
    }
  }, [appMode, accessToken, booking?.id])

  if (!booking) {
    return (
      <AppLayout title="Digital Vehicle Unlock">
        <div className="card stack-md">
          <h2 style={{ margin: 0 }}>Booking not found</h2>
          <Link to="/bookings" className="btn btn-primary" style={{ width: 'fit-content' }}>
            Back to My Bookings
          </Link>
        </div>
      </AppLayout>
    )
  }

  const matchedBay = bays.find(
    (bay) =>
      bay.assigned_vehicle_id === vehicle?.id ||
      bay.hub === (booking.pickupLocation || vehicle?.hub),
  )

  const handleRequestKey = async () => {
    setError('')
    setUnlockResult(null)
    if (isAlreadyUnlocked) {
      setError('Vehicle is already unlocked for this booking.')
      return
    }
    if (appMode !== 'live' || !accessToken) {
      if (!windowCheck.ok) {
        const cmdId = `CMD-DEMO-${Math.floor(1000 + Math.random() * 9000)}`
        setError(windowCheck.reason)
        recordBookingUnlockEvent?.(booking.id, {
          id: `demo-unl-${Date.now()}`,
          vehicle_id: booking.vehicleId,
          booking_id: booking.id,
          lock_status: 'Access Denied',
          unlock_result: 'denied',
          failure_reason: windowCheck.reason,
          adapter_mode: 'simulated_smart_lock',
          command_id: cmdId,
          unlocked_at: new Date().toISOString(),
        })
        return
      }
      const demoToken = `demo-key-${Math.random().toString(36).slice(2, 12)}`
      setTokenInfo({
        unlock_token: demoToken,
        ttl_seconds: 120,
        expires_at: new Date(Date.now() + 120000).toISOString(),
        adapter_mode: 'simulated_smart_lock',
      })
      showToast('Single-use demo unlock token issued')
      return
    }
    setLoading(true)
    try {
      const issued = await requestDigitalKeyApi(accessToken, booking.id)
      setTokenInfo(issued)
      showToast('Single-use digital unlock token issued (expires in 120s)')
    } catch (err) {
      setError(err.message || 'Could not issue digital key token.')
      await syncFromBackend?.().catch(() => {})
    } finally {
      setLoading(false)
    }
  }

  const handleUnlock = async () => {
    if (!tokenInfo?.unlock_token) return
    setError('')
    if (isAlreadyUnlocked) {
      setError('Vehicle is already unlocked for this booking.')
      return
    }
    if (appMode !== 'live' || !accessToken) {
      const cmdId = `CMD-DEMO-${Math.floor(1000 + Math.random() * 9000)}`
      if (!windowCheck.ok) {
        setTokenInfo(null)
        setError(windowCheck.reason)
        recordBookingUnlockEvent?.(booking.id, {
          id: `demo-unl-${Date.now()}`,
          vehicle_id: booking.vehicleId,
          booking_id: booking.id,
          lock_status: 'Access Denied',
          unlock_result: 'denied',
          failure_reason: windowCheck.reason,
          adapter_mode: 'simulated_smart_lock',
          command_id: cmdId,
          unlocked_at: new Date().toISOString(),
        })
        return
      }
      if (simulateFailure) {
        setError('Simulated lock timeout (Demo Mode). Retry or request a fresh key.')
        return
      }
      const nowIso = new Date().toISOString()
      const msg = `Simulated unlock succeeded for ${vehicle?.name || booking.vehicleId}.`
      setUnlockResult({
        lock_status: 'unlocked',
        command_id: cmdId,
        adapter_mode: 'simulated_smart_lock',
        message: msg,
        timestamp: nowIso,
      })
      setTokenInfo(null)
      recordBookingUnlockEvent?.(booking.id, {
        id: `demo-unl-${Date.now()}`,
        vehicle_id: booking.vehicleId,
        booking_id: booking.id,
        lock_status: 'Unlocked',
        unlock_result: 'success',
        failure_reason: null,
        adapter_mode: 'simulated_smart_lock',
        command_id: cmdId,
        unlocked_at: nowIso,
      })
      showToast('Simulated vehicle unlock confirmed')
      return
    }

    setLoading(true)
    try {
      const res = await executeDigitalUnlockApi(accessToken, booking.id, {
        unlockToken: tokenInfo.unlock_token,
        simulateFailure,
      })
      setUnlockResult(res)
      setTokenInfo(null)
      const statusData = await fetchDigitalKeyStatusApi(accessToken, booking.id)
      setCommands(statusData.commands || [])
      await syncFromBackend?.()
      showToast('Vehicle doors unlocked (Simulated Smart-Lock)')
    } catch (err) {
      setError(err.message || 'Unlock command failed.')
      const statusData = await fetchDigitalKeyStatusApi(accessToken, booking.id).catch(() => null)
      if (statusData?.commands) setCommands(statusData.commands)
      await syncFromBackend?.().catch(() => {})
    } finally {
      setLoading(false)
    }
  }

  return (
    <AppLayout
      title="Parking Bay & Digital Key Unlock"
      subtitle={`${booking.bookingCode} · ${vehicle?.name || booking.vehicleId}`}
    >
      <div className="stack-lg">
        <div className="row-between" style={{ gap: 12, flexWrap: 'wrap' }}>
          <Link to={`/bookings/${booking.id}`} className="btn btn-ghost btn-sm">
            <ArrowLeft size={15} /> Back to Booking
          </Link>
          <Link
            to={`/bookings/${booking.id}/pickup-inspection`}
            className="btn btn-primary btn-sm"
          >
            <ClipboardCheck size={15} /> Proceed to 4-Side Pickup Inspection
          </Link>
        </div>

        <section className="card stack-md">
          <div className="row-between">
            <div className="row-gap">
              <MapPin size={18} color="var(--blue-600)" />
              <h3 style={{ margin: 0, color: 'var(--navy-900)' }}>Assigned Parking Bay</h3>
            </div>
            <StatusBadge status={booking.status} />
          </div>

          <div className="grid-3">
            <div>
              <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>Pickup Hub</div>
              <div style={{ fontWeight: 700 }}>{booking.pickupLocation || vehicle?.hub}</div>
            </div>
            <div>
              <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>Bay Code &amp; Level</div>
              <div style={{ fontWeight: 700 }}>
                {matchedBay ? `${matchedBay.bay_code} (${matchedBay.level})` : 'Assigned Smart Bay'}
              </div>
            </div>
            <div>
              <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>EV Charging</div>
              <div style={{ fontWeight: 700 }}>{matchedBay?.ev_charger ? 'Equipped' : 'Standard Bay'}</div>
            </div>
          </div>
        </section>

        <MobileUnlockPanel
          vehicle={vehicle}
          booking={booking}
          title="Mobile Car Unlock"
        />

        <section className="card stack-md">
          <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
            <div className="row-gap">
              <KeyRound size={18} color="var(--blue-600)" />
              <h3 style={{ margin: 0, color: 'var(--navy-900)' }}>
                Simulated Smart-Lock Key Access
              </h3>
            </div>
            <StatusBadge
              status={isDenied ? 'Access Denied' : isAlreadyUnlocked ? 'Unlocked' : 'Single-Use · 120s'}
            />
          </div>

          <p style={{ margin: 0, fontSize: 13, color: 'var(--slate-600)' }}>
            This adapter demonstrates single-use cryptographic key issuance, bounded retries,
            and command logging. Real hardware door locks require OEM telematics or IoT modules.
          </p>

          {(error || isDenied) && (
            <div className="alert-error" role="alert">
              <AlertTriangle size={16} />
              <span>{error || windowCheck.reason}</span>
            </div>
          )}

          {unlockResult && !isDenied && (
            <div
              className="card stack-xs"
              style={{ background: 'var(--emerald-100)', borderColor: '#6ee7b7', color: 'var(--emerald-700)' }}
            >
              <div className="row-gap" style={{ fontWeight: 700 }}>
                <CheckCircle2 size={17} /> {unlockResult.message}
              </div>
              <div style={{ fontSize: 12 }}>
                Command ID: {unlockResult.command_id} · Adapter: {unlockResult.adapter_mode}
              </div>
            </div>
          )}

          <label className="row-gap" style={{ fontSize: 13 }}>
            <input
              type="checkbox"
              checked={simulateFailure}
              onChange={(e) => setSimulateFailure(e.target.checked)}
              disabled={isDenied || isAlreadyUnlocked}
            />
            <span>Simulate Telematics Timeout Failure (tests retry + Fleet Manager alert)</span>
          </label>

          <div className="row-gap" style={{ flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={handleRequestKey}
              disabled={loading || isDenied || isAlreadyUnlocked}
            >
              <KeyRound size={15} />{' '}
              {isAlreadyUnlocked ? 'Already Unlocked' : 'Issue Digital Key Token'}
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={handleUnlock}
              disabled={loading || !tokenInfo || isDenied || isAlreadyUnlocked}
            >
              <LockOpen size={15} />{' '}
              {isAlreadyUnlocked ? 'Vehicle Unlocked' : 'Unlock Vehicle Now'}
            </button>
          </div>

          {tokenInfo && !isDenied && !isAlreadyUnlocked && (
            <div style={{ fontSize: 12, color: 'var(--slate-600)' }}>
              Active single-use token ready (TTL {tokenInfo.ttl_seconds}s · expires{' '}
              {formatISTTime(tokenInfo.expires_at)}).
            </div>
          )}
        </section>

        {commands.length > 0 && (
          <section className="card stack-sm">
            <h3 style={{ margin: 0, color: 'var(--navy-900)' }}>Unlock Command Audit Log</h3>
            <div className="stack-xs">
              {commands.map((cmd) => (
                <div
                  key={cmd.command_id}
                  className="row-between"
                  style={{ fontSize: 13, padding: '8px 0', borderBottom: '1px solid var(--slate-100)' }}
                >
                  <div>
                    <strong>{cmd.command_id}</strong> · {cmd.message}
                  </div>
                  <StatusBadge status={cmd.status} />
                </div>
              ))}
            </div>
          </section>
        )}
      </div>
    </AppLayout>
  )
}
