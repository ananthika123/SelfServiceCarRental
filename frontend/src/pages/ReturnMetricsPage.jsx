import { ArrowLeft, CheckCircle2, ReceiptText } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AppLayout } from '../components/AppLayout'
import { FuelOdometerForm } from '../components/FuelOdometerForm'
import { useRental } from '../context/useRental'
import { fetchInspectionPhotosApi } from '../services/api'
import { PRICING_CONFIG, formatINR } from '../utils/currency'

export function ReturnMetricsPage() {
  const { bookingId } = useParams()
  const { appMode, accessToken, bookings, vehicles, returnDrafts, saveReturnDraft, finalizeReturn } = useRental()
  const navigate = useNavigate()

  const booking = bookings.find((b) => b.id === bookingId || b.bookingCode === bookingId)
  const vehicle = booking
    ? vehicles.find((v) => v.id === booking.vehicleId)
    : null
  const draft = booking ? returnDrafts[booking.id] : returnDrafts[bookingId]
  const [hydratingKey, setHydratingKey] = useState('')
  const restoringDraft =
    !draft && appMode === 'live' && Boolean(accessToken && booking?.id) && hydratingKey !== booking?.id

  useEffect(() => {
    if (draft || appMode !== 'live' || !accessToken || !booking?.id) return
    let cancelled = false
    fetchInspectionPhotosApi(accessToken, booking.id, 'return')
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
          saveReturnDraft(booking.id, {
            photos: restoredPhotos,
            damageReported: false,
            damageSeverity: 'None',
            notes: '',
          })
        }
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setHydratingKey(booking.id)
      })
    return () => {
      cancelled = true
    }
  }, [draft, appMode, accessToken, booking?.id, saveReturnDraft])

  const pickupOdo = booking?.pickupInspection?.odometerKm ?? vehicle?.odometerKm ?? 0
  const pickupFuel = booking?.pickupInspection?.fuelLevel ?? vehicle?.fuelLevel ?? 90

  const [odometerKm, setOdometerKm] = useState(() => String(pickupOdo + 145))
  const [fuelLevel, setFuelLevel] = useState(() => Math.max(20, pickupFuel - 8))
  const [errors, setErrors] = useState({})
  const [submitting, setSubmitting] = useState(false)

  if (!booking || !vehicle) {
    return (
      <AppLayout title="Booking Not Found">
        <div className="card stack-md">
          <p style={{ margin: 0 }}>Could not find booking {bookingId}.</p>
          <Link to="/bookings" className="btn btn-primary" style={{ width: 'fit-content' }}>
            Back to My Bookings
          </Link>
        </div>
      </AppLayout>
    )
  }

  if (booking.status === 'Completed' && booking.returnInspection) {
    return (
      <AppLayout title="Return Inspection Completed">
        <div className="card stack-md">
          <h2 style={{ margin: 0, color: 'var(--navy-900)' }}>
            Your return inspection has already been submitted.
          </h2>
          <p style={{ margin: 0, color: 'var(--slate-600)' }}>
            Return readings and photos are recorded. View your digital return receipt below.
          </p>
          <Link
            to={`/bookings/${booking.id}/receipt`}
            className="btn btn-primary"
            style={{ width: 'fit-content' }}
          >
            View Digital Receipt
          </Link>
        </div>
      </AppLayout>
    )
  }

  if (restoringDraft) {
    return (
      <AppLayout title="Fuel & Odometer Recording">
        <div className="card stack-md">
          <p style={{ margin: 0, color: 'var(--slate-600)' }}>
            Restoring uploaded return inspection photos...
          </p>
        </div>
      </AppLayout>
    )
  }

  if (!draft) {
    return (
      <AppLayout title="Fuel & Odometer Recording">
        <div className="card stack-md">
          <h2 style={{ margin: 0, color: 'var(--navy-900)' }}>
            Return photos required first
          </h2>
          <p style={{ margin: 0, color: 'var(--slate-600)' }}>
            Please upload the four-side return inspection photos before recording
            final fuel and odometer values.
          </p>
          <Link
            to={`/bookings/${booking.id}/return-inspection`}
            className="btn btn-primary"
            style={{ width: 'fit-content' }}
          >
            Go to Return Inspection
          </Link>
        </div>
      </AppLayout>
    )
  }

  const parsedOdo = Number(odometerKm)
  const distanceKm =
    Number.isFinite(parsedOdo) && parsedOdo >= pickupOdo
      ? parsedOdo - pickupOdo
      : 0
  const includedKm = booking.days * PRICING_CONFIG.includedKmPerDay
  const extraKm = Math.max(0, distanceKm - includedKm)
  const extraMileageFee = Number((extraKm * PRICING_CONFIG.extraKmRate).toFixed(2))
  const fuelDrop = Math.max(0, pickupFuel - Number(fuelLevel))
  const refuelFee =
    fuelDrop > PRICING_CONFIG.fuelTolerancePct
      ? Number((fuelDrop * PRICING_CONFIG.refuelRatePerPct).toFixed(2))
      : 0
  const baseFee = booking.days * booking.dailyRate
  const gstTax = Number((booking.taxAmount ?? baseFee * PRICING_CONFIG.gstRate).toFixed(2))
  const damageFee = 0
  const serviceFee = PRICING_CONFIG.platformServiceFee
  const previewTotal =
    baseFee +
    gstTax +
    extraMileageFee +
    refuelFee +
    damageFee +
    serviceFee

  const handleSubmit = async (e) => {
    e.preventDefault()
    const nextErrors = {}
    if (!Number.isFinite(parsedOdo) || parsedOdo < pickupOdo) {
      nextErrors.odometer = `Return odometer cannot be lower than pickup baseline (${pickupOdo.toLocaleString()} km).`
    }
    if (fuelLevel < 0 || fuelLevel > 100) {
      nextErrors.fuel = 'Fuel percentage must be between 0% and 100%.'
    }
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) return

    setSubmitting(true)
    setErrors({})
    try {
      await finalizeReturn(booking.id, {
        odometerKm: parsedOdo,
        fuelLevel,
      })
      navigate(`/bookings/${booking.id}/receipt`)
    } catch (err) {
      setErrors({ submit: err.message || 'Failed to finalize return inspection.' })
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AppLayout
      title="Fuel & Odometer Recording"
      subtitle={`${booking.id} · ${vehicle.name} return metrics`}
    >
      <div className="stack-lg">
        <div className="row-between">
          <Link
            to={`/bookings/${booking.id}/return-inspection`}
            className="btn btn-ghost btn-sm"
          >
            <ArrowLeft size={15} /> Back to Return Photos
          </Link>
          <div className="step-tracker">
            <span className="step-chip done">1. Return Photos</span>
            <span className="step-chip current">2. Fuel &amp; Odometer</span>
            <span className="step-chip">3. Digital Receipt</span>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="stack-lg">
          <section className="card stack-md">
            {errors.submit && <div className="alert-error">{errors.submit}</div>}

            <div className="row-between">
              <h2 style={{ margin: 0, fontSize: 18, color: 'var(--navy-900)' }}>
                Record Ending Vehicle Metrics
              </h2>
              <span className="badge badge-active tabular">
                Pickup Baseline: {pickupOdo.toLocaleString()} km · {pickupFuel}%
              </span>
            </div>

            <FuelOdometerForm
              odometerKm={odometerKm}
              onOdometerChange={setOdometerKm}
              fuelLevel={fuelLevel}
              onFuelChange={setFuelLevel}
              minOdometerKm={pickupOdo}
              odometerError={errors.odometer}
              fuelError={errors.fuel}
              fuelLabel={`Return ${vehicle.fuelType} Level (%)`}
            />
          </section>

          <section className="card stack-md">
            <div className="row-gap">
              <ReceiptText size={18} color="var(--blue-600)" />
              <h2 style={{ margin: 0, fontSize: 17, color: 'var(--navy-900)' }}>
                Estimated Return Settlement Preview
              </h2>
            </div>

            <div className="grid-2" style={{ gap: 14 }}>
              <div className="alert-info">
                <span className="tabular">
                  Distance Driven: <strong>{distanceKm.toLocaleString()} km</strong>{' '}
                  (Included: {includedKm.toLocaleString()} km)
                </span>
              </div>
              <div className="alert-info">
                <span className="tabular">
                  Fuel Delta: <strong>-{fuelDrop}%</strong> (No refuel charge within
                  5% tolerance)
                </span>
              </div>
            </div>

            <div
              style={{
                padding: 16,
                borderRadius: 12,
                background: 'var(--slate-50)',
                border: '1px solid var(--slate-200)',
              }}
              className="stack-sm"
            >
              <div className="row-between" style={{ fontSize: 14 }}>
                <span>
                  Base Rental ({booking.days} days × {formatINR(booking.dailyRate)})
                </span>
                <strong className="tabular">{formatINR(baseFee, { decimals: 2 })}</strong>
              </div>
              <div className="row-between" style={{ fontSize: 14 }}>
                <span>GST (18%)</span>
                <strong className="tabular">{formatINR(gstTax, { decimals: 2 })}</strong>
              </div>
              <div className="row-between" style={{ fontSize: 14 }}>
                <span>Extra Mileage ({extraKm} km × {formatINR(PRICING_CONFIG.extraKmRate)}/km)</span>
                <strong className="tabular">{formatINR(extraMileageFee, { decimals: 2 })}</strong>
              </div>
              <div className="row-between" style={{ fontSize: 14 }}>
                <span>Refueling Adjustment ({formatINR(PRICING_CONFIG.refuelRatePerPct)}/%)</span>
                <strong className="tabular">{formatINR(refuelFee, { decimals: 2 })}</strong>
              </div>
              <div className="row-between" style={{ fontSize: 14 }}>
                <span>
                  Damage Assessment{' '}
                  {draft.damageReported
                    ? '(Pending Authorized Admin Review)'
                    : '(None Reported)'}
                </span>
                <strong className="tabular">{formatINR(damageFee, { decimals: 2 })}</strong>
              </div>
              <div className="row-between" style={{ fontSize: 14 }}>
                <span>Platform Inspection Fee</span>
                <strong className="tabular">{formatINR(serviceFee, { decimals: 2 })}</strong>
              </div>
              <div
                className="row-between"
                style={{
                  borderTop: '1px solid var(--slate-300)',
                  paddingTop: 10,
                  fontSize: 17,
                }}
              >
                <strong>Total Settlement</strong>
                <strong className="tabular" style={{ color: 'var(--navy-900)' }}>
                  {formatINR(previewTotal, { decimals: 2 })}
                </strong>
              </div>
            </div>

            {errors.submit && <div className="alert-error">{errors.submit}</div>}

            <div className="row-between">
              <Link
                to={`/bookings/${booking.id}/return-inspection`}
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
                {submitting
                  ? 'Finalizing Return...'
                  : 'Submit Return & Generate Digital Receipt'}
              </button>
            </div>
          </section>
        </form>
      </div>
    </AppLayout>
  )
}
