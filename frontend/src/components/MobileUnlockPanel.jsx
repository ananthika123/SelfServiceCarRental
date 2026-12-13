import {
  AlertTriangle,
  CarFront,
  CheckCircle2,
  Clock,
  Loader2,
  Lock,
  LockOpen,
  ShieldAlert,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useRental } from '../context/useRental'
import { fetchVehicleLockStatusApi, unlockVehicleApi } from '../services/api'
import { evaluateBookingUnlockWindowIST, formatIST } from '../utils/datetime'
import { StatusBadge } from './StatusBadge'

function LockStatusIcon({ lockStatus }) {
  if (lockStatus === 'Unlocking') return <Loader2 size={18} className="spin" color="var(--blue-600)" />
  if (lockStatus === 'Unlocked') return <LockOpen size={18} color="var(--emerald-700)" />
  if (lockStatus === 'Access Denied') return <ShieldAlert size={18} color="var(--rose-700)" />
  return <Lock size={18} color="var(--navy-900)" />
}

export function MobileUnlockPanel({ vehicle, booking = null, title = 'Mobile Car Unlock' }) {
  const {
    appMode,
    accessToken,
    user,
    showToast,
    recordBookingUnlockEvent,
    syncFromBackend,
  } = useRental()

  const vehicleId = vehicle?.id || booking?.vehicleId || ''
  const bookingId = booking?.id || ''

  const demoWindowCheck = useMemo(
    () => evaluateBookingUnlockWindowIST(booking),
    [booking],
  )

  const liveKey = `${vehicleId}:${bookingId}:${appMode}:live`
  const [liveState, setLiveState] = useState({
    key: '',
    status: 'Locked',
    history: [],
    denial: '',
  })
  const [unlocking, setUnlocking] = useState(false)
  const [actionFeedback, setActionFeedback] = useState({ key: '', success: '', error: '' })
  const [simulateFailure, setSimulateFailure] = useState(false)

  const initialLoading =
    appMode === 'live' && Boolean(accessToken && vehicleId) && liveState.key !== liveKey

  const liveStatus = liveState.key === liveKey ? liveState.status : 'Locked'
  const liveHistory = useMemo(
    () => (liveState.key === liveKey ? liveState.history : []),
    [liveState, liveKey],
  )
  const liveDenial = liveState.key === liveKey ? liveState.denial : ''
  const successMsg = actionFeedback.key === liveKey ? actionFeedback.success : ''
  const actionErrorMsg = actionFeedback.key === liveKey ? actionFeedback.error : ''

  // Derive authoritative UI state consistently across all screens in Demo mode, or from Live API
  const lockStatus = useMemo(() => {
    if (unlocking) return 'Unlocking'
    if (appMode === 'live' && accessToken) return liveStatus
    if (!demoWindowCheck.ok) return 'Access Denied'
    if (booking?.isUnlocked) return 'Unlocked'
    if (booking?.lockStatus === 'Access Denied') return 'Access Denied'
    return 'Locked'
  }, [unlocking, appMode, accessToken, liveStatus, demoWindowCheck.ok, booking?.isUnlocked, booking?.lockStatus])

  const history = useMemo(() => {
    if (appMode === 'live' && accessToken) return liveHistory
    return booking?.unlockHistory || []
  }, [appMode, accessToken, liveHistory, booking?.unlockHistory])

  const effectiveErrorMsg = useMemo(() => {
    if (actionErrorMsg) return actionErrorMsg
    if (appMode === 'live' && accessToken) return liveDenial
    if (!demoWindowCheck.ok) return demoWindowCheck.reason
    if (booking?.lockStatus === 'Access Denied' && booking?.denialReason) return booking.denialReason
    return ''
  }, [actionErrorMsg, appMode, accessToken, liveDenial, demoWindowCheck.ok, demoWindowCheck.reason, booking?.lockStatus, booking?.denialReason])

  const loadLiveStatus = useCallback(async () => {
    if (appMode !== 'live' || !accessToken || !vehicleId) return null
    try {
      const data = await fetchVehicleLockStatusApi(accessToken, vehicleId, bookingId)
      setLiveState({
        key: liveKey,
        status: data.lock_status || 'Locked',
        history: data.unlock_history || [],
        denial: data.lock_status === 'Access Denied' && data.denial_reason ? data.denial_reason : '',
      })
      return data
    } catch (err) {
      setLiveState((prev) => ({
        key: liveKey,
        status: prev.key === liveKey ? prev.status : 'Locked',
        history: prev.key === liveKey ? prev.history : [],
        denial: err.message || 'Unable to verify vehicle lock status.',
      }))
      return null
    }
  }, [appMode, accessToken, vehicleId, bookingId, liveKey])

  useEffect(() => {
    if (appMode !== 'live' || !accessToken || !vehicleId) return undefined
    let cancelled = false
    fetchVehicleLockStatusApi(accessToken, vehicleId, bookingId)
      .then((data) => {
        if (cancelled) return
        setLiveState({
          key: liveKey,
          status: data.lock_status || 'Locked',
          history: data.unlock_history || [],
          denial: data.lock_status === 'Access Denied' && data.denial_reason ? data.denial_reason : '',
        })
      })
      .catch((err) => {
        if (!cancelled) {
          setLiveState({
            key: liveKey,
            status: 'Locked',
            history: [],
            denial: err.message || 'Unable to verify vehicle lock status.',
          })
        }
      })
    return () => {
      cancelled = true
    }
  }, [appMode, accessToken, vehicleId, bookingId, liveKey])

  const handleUnlockCar = async () => {
    if (!vehicleId || unlocking || lockStatus === 'Unlocked') return
    setActionFeedback({ key: liveKey, success: '', error: '' })
    setUnlocking(true)

    if (appMode !== 'live' || !accessToken) {
      const cmdId = `CMD-DEMO-${Math.floor(1000 + Math.random() * 9000)}`
      await new Promise((r) => setTimeout(r, 200))

      const check = evaluateBookingUnlockWindowIST(booking)
      if (!check.ok) {
        const entry = {
          id: `demo-unl-${Date.now()}`,
          vehicle_id: vehicleId,
          booking_id: bookingId || null,
          customer_id: user?.id || 'demo-user',
          lock_status: 'Access Denied',
          unlock_result: 'denied',
          failure_reason: check.reason,
          adapter_mode: 'simulated_smart_lock',
          command_id: cmdId,
          unlocked_at: new Date().toISOString(),
        }
        setActionFeedback({ key: liveKey, success: '', error: check.reason })
        recordBookingUnlockEvent?.(bookingId, entry)
        setUnlocking(false)
        return
      }
      if (booking?.isUnlocked) {
        setActionFeedback({
          key: liveKey,
          success: '',
          error: 'Vehicle is already unlocked for this booking.',
        })
        setUnlocking(false)
        return
      }
      if (simulateFailure) {
        const failReason = 'Simulated lock timeout: vehicle telematics unit did not acknowledge.'
        const entry = {
          id: `demo-unl-${Date.now()}`,
          vehicle_id: vehicleId,
          booking_id: bookingId || null,
          customer_id: user?.id || 'demo-user',
          lock_status: 'Locked',
          unlock_result: 'failed',
          failure_reason: failReason,
          adapter_mode: 'simulated_smart_lock',
          command_id: cmdId,
          unlocked_at: new Date().toISOString(),
        }
        setActionFeedback({ key: liveKey, success: '', error: failReason })
        recordBookingUnlockEvent?.(bookingId, entry)
        setUnlocking(false)
        return
      }

      const entry = {
        id: `demo-unl-${Date.now()}`,
        vehicle_id: vehicleId,
        booking_id: bookingId || null,
        customer_id: user?.id || 'demo-user',
        lock_status: 'Unlocked',
        unlock_result: 'success',
        failure_reason: null,
        adapter_mode: 'simulated_smart_lock',
        command_id: cmdId,
        unlocked_at: new Date().toISOString(),
      }
      setActionFeedback({
        key: liveKey,
        success: `Unlocked ${vehicle?.name || vehicleId} (Command ${cmdId}). Demo simulation — physical doors require OEM/BLE hardware.`,
        error: '',
      })
      recordBookingUnlockEvent?.(bookingId, entry)
      showToast('Vehicle unlocked (Demo Simulation)')
      setUnlocking(false)
      return
    }

    try {
      const res = await unlockVehicleApi(accessToken, vehicleId, {
        bookingId,
        simulateFailure,
      })
      setLiveState({
        key: liveKey,
        status: res.lock_status || 'Unlocked',
        history: res.unlock_history || [],
        denial: '',
      })
      setActionFeedback({
        key: liveKey,
        success: `${res.message} (Command ${res.command_id}). ${res.notice}`,
        error: '',
      })
      await syncFromBackend?.()
      showToast('Vehicle unlocked.')
    } catch (err) {
      const detail = err.message || 'Unlock failed.'
      setActionFeedback({ key: liveKey, success: '', error: detail })
      const latest = await loadLiveStatus().catch(() => null)
      if (!latest) {
        if (err.status === 403) {
          setLiveState((prev) => ({
            key: liveKey,
            status: 'Access Denied',
            history: prev.key === liveKey ? prev.history : [],
            denial: detail,
          }))
        } else if (err.status === 409) {
          setLiveState((prev) => ({
            key: liveKey,
            status: 'Unlocked',
            history: prev.key === liveKey ? prev.history : [],
            denial: '',
          }))
        }
      }
      await syncFromBackend?.().catch(() => {})
    } finally {
      setUnlocking(false)
    }
  }

  return (
    <section className="card stack-md" data-testid="mobile-unlock-panel">
      <div className="row-between" style={{ gap: 10, flexWrap: 'wrap' }}>
        <div className="row-gap">
          <LockStatusIcon lockStatus={lockStatus} />
          <div>
            <h3 style={{ margin: 0, color: 'var(--navy-900)' }}>{title}</h3>
            <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
              Demo Simulation · verified in Asia/Kolkata (IST) before unlock
            </div>
          </div>
        </div>
        <div className="row-gap" data-testid="lock-status-indicator">
          <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--slate-500)' }}>
            Lock Status:
          </span>
          <StatusBadge status={lockStatus} />
        </div>
      </div>

      <div className="grid-2" style={{ gap: 12 }}>
        <div
          style={{
            padding: 12,
            borderRadius: 10,
            background: 'var(--slate-50)',
            border: '1px solid var(--slate-200)',
          }}
        >
          <div style={{ fontSize: 12, color: 'var(--slate-500)', marginBottom: 4 }}>
            Assigned Vehicle Details
          </div>
          <div className="row-gap" style={{ fontWeight: 700, color: 'var(--navy-900)' }}>
            <CarFront size={15} /> {vehicle?.name || vehicleId || 'Unknown Vehicle'}
          </div>
          <div style={{ fontSize: 12, color: 'var(--slate-600)', marginTop: 2 }}>
            {vehicle?.plate ? `Plate ${vehicle.plate} · ` : ''}
            {booking?.pickupLocation || vehicle?.hub || 'Assigned Hub'}
          </div>
        </div>

        <div
          style={{
            padding: 12,
            borderRadius: 10,
            background: 'var(--slate-50)',
            border: '1px solid var(--slate-200)',
          }}
        >
          <div style={{ fontSize: 12, color: 'var(--slate-500)', marginBottom: 4 }}>
            Booking Status &amp; Pickup Window (IST)
          </div>
          {booking ? (
            <>
              <div className="row-gap">
                <strong className="tabular">{booking.bookingCode || booking.id}</strong>
                <StatusBadge status={booking.status} />
              </div>
              <div style={{ fontSize: 12, color: 'var(--slate-600)', marginTop: 4 }}>
                {booking.pickupDate} {booking.pickupTime || '10:00'} IST → {booking.returnDate}{' '}
                {booking.returnTime || '10:00'} IST
              </div>
            </>
          ) : (
            <div className="row-gap" style={{ marginTop: 2 }}>
              <StatusBadge status="No Booking" />
              <span style={{ fontSize: 12, color: 'var(--slate-600)' }}>
                Active booking required to unlock
              </span>
            </div>
          )}
        </div>
      </div>

      {initialLoading && (
        <div className="alert-info">
          <Loader2 size={15} className="spin" />
          <span>Checking live lock status and unlock authorization...</span>
        </div>
      )}

      {successMsg && lockStatus === 'Unlocked' && (
        <div
          role="status"
          data-testid="unlock-success-message"
          style={{
            padding: '12px 14px',
            borderRadius: 10,
            background: 'var(--emerald-100)',
            color: 'var(--emerald-700)',
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            fontSize: 13,
            fontWeight: 600,
          }}
        >
          <CheckCircle2 size={17} />
          <span>{successMsg}</span>
        </div>
      )}

      {effectiveErrorMsg && (
        <div className="alert-error" role="alert" data-testid="unlock-error-message">
          <AlertTriangle size={16} />
          <span>{effectiveErrorMsg}</span>
        </div>
      )}

      <div className="row-between" style={{ gap: 12, flexWrap: 'wrap' }}>
        <label className="row-gap" style={{ fontSize: 13, color: 'var(--slate-600)' }}>
          <input
            type="checkbox"
            checked={simulateFailure}
            onChange={(e) => setSimulateFailure(e.target.checked)}
            disabled={unlocking || lockStatus === 'Unlocked'}
          />
          <span>Simulate lock controller failure</span>
        </label>

        <button
          type="button"
          className="btn btn-primary"
          data-testid="unlock-car-btn"
          onClick={handleUnlockCar}
          disabled={unlocking || !vehicleId || lockStatus === 'Unlocked'}
        >
          {unlocking ? (
            <>
              <Loader2 size={16} className="spin" /> Unlocking...
            </>
          ) : lockStatus === 'Unlocked' ? (
            <>
              <LockOpen size={16} /> Vehicle Unlocked
            </>
          ) : (
            <>
              <LockOpen size={16} /> Unlock Car
            </>
          )}
        </button>
      </div>

      <div className="stack-sm">
        <div className="row-between">
          <strong style={{ fontSize: 13, color: 'var(--navy-900)' }}>Unlock History</strong>
          <span style={{ fontSize: 12, color: 'var(--slate-500)' }}>
            {history.length} attempt{history.length === 1 ? '' : 's'} logged
          </span>
        </div>

        {history.length === 0 ? (
          <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
            No unlock attempts recorded yet for this booking.
          </div>
        ) : (
          <div className="stack-xs" data-testid="unlock-history-list">
            {history.map((item) => (
              <div
                key={item.id || item.command_id}
                className="row-between"
                style={{
                  fontSize: 12,
                  padding: '8px 10px',
                  borderRadius: 8,
                  background: 'var(--slate-50)',
                  border: '1px solid var(--slate-200)',
                  gap: 8,
                  flexWrap: 'wrap',
                }}
              >
                <div>
                  <strong className="tabular">{item.command_id}</strong> ·{' '}
                  <span style={{ color: 'var(--slate-600)' }}>
                    {item.failure_reason || 'Simulated smart-lock unlock confirmed'}
                  </span>
                  <div className="row-gap" style={{ gap: 4, color: 'var(--slate-500)', marginTop: 2 }}>
                    <Clock size={11} />
                    <span>{formatIST(item.unlocked_at)}</span>
                  </div>
                </div>
                <div className="row-gap">
                  <StatusBadge status={item.lock_status} />
                  <StatusBadge status={item.unlock_result} />
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  )
}
