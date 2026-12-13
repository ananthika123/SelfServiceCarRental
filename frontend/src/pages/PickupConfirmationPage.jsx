import {
  ArrowLeft,
  CheckCircle2,
  KeyRound,
  MapPin,
  ShieldCheck,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AppLayout } from '../components/AppLayout'
import { FuelOdometerForm } from '../components/FuelOdometerForm'
import { StatusBadge } from '../components/StatusBadge'
import { INSPECTION_SIDES } from '../data/mockData'
import { useRental } from '../context/useRental'
import { fetchInspectionPhotosApi } from '../services/api'
import { computeBookingQuoteINR, formatINR } from '../utils/currency'

export function PickupConfirmationPage() {
  const { bookingId } = useParams()
  const { appMode, accessToken, bookings, vehicles, pickupDrafts, savePickupDraft, confirmPickup } = useRental()
  const navigate = useNavigate()

  const booking = bookings.find((b) => b.id === bookingId || b.bookingCode === bookingId)
  const vehicle = booking
    ? vehicles.find((v) => v.id === booking.vehicleId)
    : null
  const draft = booking ? pickupDrafts[booking.id] : pickupDrafts[bookingId]
  const [hydratingKey, setHydratingKey] = useState('')
  const restoringDraft =
    !draft && appMode === 'live' && Boolean(accessToken && booking?.id) && hydratingKey !== booking?.id

  useEffect(() => {
    if (draft || appMode !== 'live' || !accessToken || !booking?.id) return
    let cancelled = false
    fetchInspectionPhotosApi(accessToken, booking.id, 'pickup')
      .then((res) => {
        if (cancelled) return
        const remote = res?.photos || {}
        if (['front', 'rear', 'left', 'right'].every((k) => Boolean(remote[k]))) {
          const restoredPhotos = {}
          for (const k of ['front', 'rear', 'left', 'right']) {
            restoredPhotos[k] = {
              name: remote[k].filename || `${k}.jpg`,
              preview: remote[k].signed_url || remote[k].path,
              uploadedAt: remote[k].uploaded_at,
              uploadStatus: 'uploaded',
              ref: remote[k],
            }
          }
          savePickupDraft(booking.id, { photos: restoredPhotos, notes: '', damageReported: false })
        }
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setHydratingKey(booking.id)
      })
    return () => {
      cancelled = true
    }
  }, [draft, appMode, accessToken, booking?.id, savePickupDraft])

  const [odometerKm, setOdometerKm] = useState(() =>
    vehicle ? String(vehicle.odometerKm) : '0',
  )
  const [fuelLevel, setFuelLevel] = useState(() =>
    vehicle ? vehicle.fuelLevel : 90,
  )
  const [acceptedTerms, setAcceptedTerms] = useState(true)
  const [errors, setErrors] = useState({})
  const [submitting, setSubmitting] = useState(false)

  if (!booking || !vehicle) {
    return (
      <AppLayout title="Booking Not Found">
        <div className="card stack-md">
          <p style={{ margin: 0 }}>Could not locate booking {bookingId}.</p>
          <Link to="/bookings" className="btn btn-primary" style={{ width: 'fit-content' }}>
            Back to My Bookings
          </Link>
        </div>
      </AppLayout>
    )
  }

  if (restoringDraft) {
    return (
      <AppLayout title="Pickup Confirmation">
        <div className="card stack-md">
          <p style={{ margin: 0, color: 'var(--slate-600)' }}>
            Restoring uploaded inspection photos...
          </p>
        </div>
      </AppLayout>
    )
  }

  if (!draft) {
    return (
      <AppLayout title="Pickup Confirmation">
        <div className="card stack-md">
          <h2 style={{ margin: 0, color: 'var(--navy-900)' }}>
            Four-side inspection required first
          </h2>
          <p style={{ margin: 0, color: 'var(--slate-600)' }}>
            Complete the four-side photo upload for {vehicle.name} before
            confirming pickup.
          </p>
          <Link
            to={`/bookings/${booking.id}/pickup-inspection`}
            className="btn btn-primary"
            style={{ width: 'fit-content' }}
          >
            Go to Four-Side Inspection
          </Link>
        </div>
      </AppLayout>
    )
  }

  const handleConfirm = async (e) => {
    e.preventDefault()
    const nextErrors = {}
    const parsedOdo = Number(odometerKm)
    if (!Number.isFinite(parsedOdo) || parsedOdo <= 0) {
      nextErrors.odometer = 'Enter a valid positive odometer reading.'
    }
    if (!acceptedTerms) {
      nextErrors.terms = 'Please confirm the inspection baseline accuracy.'
    }
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) return

    setSubmitting(true)
    setErrors({})
    try {
      await confirmPickup(booking.id, { odometerKm: parsedOdo, fuelLevel })
      navigate('/bookings')
    } catch (err) {
      setErrors({ submit: err.message || 'Could not confirm pickup.' })
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AppLayout
      title="Pickup Confirmation"
      subtitle={`${booking.id} · Verify baseline readings and unlock digital keys`}
    >
      <div className="stack-lg">
        <div className="row-between">
          <Link
            to={`/bookings/${booking.id}/pickup-inspection`}
            className="btn btn-ghost btn-sm"
          >
            <ArrowLeft size={15} /> Edit Four-Side Photos
          </Link>
          <div className="step-tracker">
            <span className="step-chip done">1. Four-Side Photos</span>
            <span className="step-chip current">2. Pickup Confirmation</span>
          </div>
        </div>

        <section className="card-navy">
          <div className="row-between">
            <div className="stack-sm">
              <div className="row-gap">
                <KeyRound size={18} color="#60a5fa" />
                <span style={{ fontSize: 13, color: 'rgba(255,255,255,0.78)' }}>
                  Digital Unlock Pass Ready
                </span>
              </div>
              <h2 style={{ margin: 0, fontSize: 24 }}>{vehicle.name}</h2>
              <div className="row-gap" style={{ fontSize: 13, color: 'rgba(255,255,255,0.78)' }}>
                <MapPin size={14} /> {booking.pickupHub} · Plate {vehicle.plate}
              </div>
            </div>

            <div
              style={{
                padding: '14px 20px',
                borderRadius: 12,
                background: 'rgba(255,255,255,0.1)',
                border: '1px solid rgba(255,255,255,0.2)',
                textAlign: 'center',
              }}
            >
              <div style={{ fontSize: 11, textTransform: 'uppercase', opacity: 0.75 }}>
                Pickup Code
              </div>
              <div
                className="tabular"
                style={{ fontSize: 24, fontWeight: 700, letterSpacing: '0.08em' }}
              >
                {booking.pickupCode}
              </div>
            </div>
          </div>
        </section>

        <section className="card stack-md">
          <h2 style={{ margin: 0, fontSize: 17, color: 'var(--navy-900)' }}>
            Verified 4-Side Baseline Photos
          </h2>
          <div className="grid-4">
            {INSPECTION_SIDES.map((side) => {
              const photo = draft.photos?.[side.key]
              return (
                <div
                  key={side.key}
                  style={{
                    border: '1px solid var(--slate-200)',
                    borderRadius: 10,
                    overflow: 'hidden',
                  }}
                >
                  <img
                    src={photo?.preview}
                    alt={side.label}
                    style={{
                      width: '100%',
                      aspectRatio: '16 / 10',
                      objectFit: 'cover',
                      display: 'block',
                    }}
                  />
                  <div
                    style={{
                      padding: '8px 10px',
                      fontSize: 12,
                      fontWeight: 600,
                      color: 'var(--navy-900)',
                    }}
                  >
                    {side.label}
                  </div>
                </div>
              )
            })}
          </div>
          {draft.notes && (
            <div className="alert-info">
              <ShieldCheck size={16} />
              <span>Notes: {draft.notes}</span>
            </div>
          )}
        </section>

        {(() => {
          const quote = computeBookingQuoteINR({
            dailyRate: booking.dailyRate || vehicle.dailyRate,
            days: booking.days || 1,
            category: vehicle.category,
            explicitDeposit: booking.securityDepositAmount ?? vehicle.depositAmount,
          })
          const baseSubtotal = booking.subtotalAmount ?? quote.subtotalAmount
          const gstTax = booking.taxAmount ?? quote.taxAmount
          const finalPayable = booking.estimatedTotal ?? quote.totalAmount
          const depositAmt = booking.securityDepositAmount ?? quote.depositAmount
          return (
            <section className="card stack-sm">
              <div className="row-between" style={{ gap: 10, flexWrap: 'wrap' }}>
                <h2 style={{ margin: 0, fontSize: 17, color: 'var(--navy-900)' }}>
                  Booking INR Price &amp; Payment Summary
                </h2>
                <div className="row-gap">
                  <StatusBadge status={booking.paymentStatus || 'Pending'} />
                  <span className="badge badge-active">
                    {booking.paymentMethod || 'Pay at Pickup'}
                  </span>
                </div>
              </div>
              <div
                className="stack-sm"
                style={{
                  padding: 14,
                  borderRadius: 10,
                  background: 'var(--slate-50)',
                  border: '1px solid var(--slate-200)',
                }}
              >
                <div className="row-between" style={{ fontSize: 14 }}>
                  <span>Daily Rental Rate</span>
                  <strong className="tabular">{formatINR(booking.dailyRate || vehicle.dailyRate)}/day</strong>
                </div>
                <div className="row-between" style={{ fontSize: 14 }}>
                  <span>Number of Rental Days</span>
                  <strong className="tabular">{booking.days || 1}</strong>
                </div>
                <div className="row-between" style={{ fontSize: 14 }}>
                  <span>Base Rental Amount</span>
                  <strong className="tabular">{formatINR(baseSubtotal, { decimals: 2 })}</strong>
                </div>
                <div className="row-between" style={{ fontSize: 14 }}>
                  <span>GST (18%)</span>
                  <strong className="tabular">{formatINR(gstTax, { decimals: 2 })}</strong>
                </div>
                <div
                  className="row-between"
                  style={{ borderTop: '1px solid var(--slate-200)', paddingTop: 8, fontSize: 16 }}
                >
                  <strong>Final Payable Amount</strong>
                  <strong className="tabular" style={{ color: 'var(--navy-900)' }}>
                    {formatINR(finalPayable, { decimals: 2 })}
                  </strong>
                </div>
                <div className="row-between" style={{ fontSize: 13, color: 'var(--slate-600)' }}>
                  <span>Refundable Security Deposit (Separate)</span>
                  <strong className="tabular">{formatINR(depositAmt)}</strong>
                </div>
              </div>
            </section>
          )
        })()}

        <form onSubmit={handleConfirm} className="card stack-md">
          <h2 style={{ margin: 0, fontSize: 17, color: 'var(--navy-900)' }}>
            Confirm Starting Odometer &amp; Fuel Baseline
          </h2>

          <FuelOdometerForm
            odometerKm={odometerKm}
            onOdometerChange={setOdometerKm}
            fuelLevel={fuelLevel}
            onFuelChange={setFuelLevel}
            odometerError={errors.odometer}
            fuelLabel="Starting Fuel / Charge (%)"
          />

          <label
            className="row-gap"
            style={{ fontSize: 14, fontWeight: 600, cursor: 'pointer' }}
          >
            <input
              type="checkbox"
              checked={acceptedTerms}
              onChange={(e) => setAcceptedTerms(e.target.checked)}
            />
            I confirm the 4-side photos and starting metrics accurately reflect
            vehicle condition at pickup.
          </label>
          {errors.terms && <span className="field-error">{errors.terms}</span>}
          {errors.submit && <div className="alert-error">{errors.submit}</div>}

          <div className="row-between">
            <Link
              to={`/bookings/${booking.id}/pickup-inspection`}
              className="btn btn-secondary"
            >
              Back to Photos
            </Link>
            <button
              type="submit"
              className="btn btn-primary"
              disabled={submitting}
            >
              <CheckCircle2 size={17} />
              {submitting ? 'Confirming Pickup...' : 'Confirm Pickup & Unlock Vehicle'}
            </button>
          </div>
        </form>
      </div>
    </AppLayout>
  )
}
