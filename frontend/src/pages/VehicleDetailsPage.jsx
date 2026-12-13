import {
  ArrowLeft,
  Calendar,
  CheckCircle2,
  Clock,
  Fuel,
  Gauge,
  MapPin,
  Settings2,
  ShieldCheck,
  Users,
} from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AppLayout } from '../components/AppLayout'
import { MobileUnlockPanel } from '../components/MobileUnlockPanel'
import { StatusBadge } from '../components/StatusBadge'
import { useRental } from '../context/useRental'
import { RENTAL_HUBS } from '../data/mockData'
import { computeBookingQuoteINR, formatINR } from '../utils/currency'

function offsetDateIso(offsetDays) {
  const d = new Date()
  d.setDate(d.getDate() + offsetDays)
  const yyyy = d.getFullYear()
  const mm = String(d.getMonth() + 1).padStart(2, '0')
  const dd = String(d.getDate()).padStart(2, '0')
  return `${yyyy}-${mm}-${dd}`
}

export function VehicleDetailsPage() {
  const { vehicleId } = useParams()
  const { vehicles, bookings, createBooking } = useRental()
  const navigate = useNavigate()

  const vehicle = vehicles.find((v) => v.id === vehicleId)

  const [pickupLocation, setPickupLocation] = useState('')
  const [returnLocation, setReturnLocation] = useState('')
  const [pickupDate, setPickupDate] = useState(() => offsetDateIso(0))
  const [pickupTime, setPickupTime] = useState('09:00')
  const [returnDate, setReturnDate] = useState(() => offsetDateIso(3))
  const [returnTime, setReturnTime] = useState('10:00')
  const [paymentMethod, setPaymentMethod] = useState('Pay at Pickup')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  if (!vehicle) {
    return (
      <AppLayout title="Vehicle Not Found">
        <div className="card stack-md">
          <p style={{ margin: 0 }}>
            The requested vehicle could not be found in the fleet catalog.
          </p>
          <Link
            to="/vehicles"
            className="btn btn-primary"
            style={{ width: 'fit-content' }}
          >
            Back to Fleet
          </Link>
        </div>
      </AppLayout>
    )
  }

  const matchingBooking =
    bookings.find(
      (b) => b.vehicleId === vehicle.id && (b.status === 'Active' || b.status === 'Reserved'),
    ) || null

  const locationOptions = Array.from(
    new Set([vehicle.hub, ...RENTAL_HUBS].filter(Boolean)),
  )
  const activePickupLocation = pickupLocation || vehicle.hub || RENTAL_HUBS[0]
  const activeReturnLocation = returnLocation || activePickupLocation

  const startMs = new Date(`${pickupDate}T${pickupTime}`).getTime()
  const endMs = new Date(`${returnDate}T${returnTime}`).getTime()
  const isValidInterval =
    Number.isFinite(startMs) && Number.isFinite(endMs) && endMs > startMs
  const dayCount = isValidInterval
    ? Math.max(1, Math.ceil((endMs - startMs) / (1000 * 60 * 60 * 24)))
    : 0
  const quote = computeBookingQuoteINR({
    dailyRate: vehicle.dailyRate,
    days: dayCount || 1,
    category: vehicle.category,
    explicitDeposit: vehicle.depositAmount,
  })
  const canBook = vehicle.status === 'Available'

  const handleBook = async (e) => {
    e.preventDefault()
    if (!canBook) {
      setError(`This vehicle is currently ${vehicle.status}.`)
      return
    }
    if (!pickupDate || !returnDate || !isValidInterval) {
      setError('Return date and time must be after pickup date and time.')
      return
    }
    setError('')
    setSubmitting(true)
    try {
      const created = await createBooking({
        vehicleId: vehicle.id,
        pickupDate,
        returnDate,
        pickupTime,
        returnTime,
        pickupLocation: activePickupLocation,
        returnLocation: activeReturnLocation,
        paymentMethod,
      })
      if (created) {
        if (paymentMethod === 'Demo UPI') {
          navigate(`/bookings/${created.id}/payment`)
        } else {
          navigate(`/bookings/${created.id}/pickup-inspection`)
        }
      }
    } catch (err) {
      setError(err.message || 'Could not create booking.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AppLayout
      title={vehicle.name}
      subtitle={`${vehicle.category} · ${vehicle.hub}`}
    >
      <div className="stack-lg">
        <div>
          <Link to="/vehicles" className="btn btn-ghost btn-sm">
            <ArrowLeft size={15} /> Back to Available Vehicles
          </Link>
        </div>

        <div className="grid-2" style={{ alignItems: 'start' }}>
          <div className="stack-md">
            <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
              <img
                src={vehicle.image}
                alt={vehicle.name}
                style={{
                  width: '100%',
                  aspectRatio: '16 / 10',
                  objectFit: 'cover',
                  display: 'block',
                }}
              />
            </div>

            <div className="card stack-md">
              <div className="row-between">
                <h2 style={{ margin: 0, fontSize: 18, color: 'var(--navy-900)' }}>
                  Vehicle Specifications
                </h2>
                <StatusBadge status={vehicle.status} />
              </div>

              <p style={{ margin: 0, fontSize: 14, color: 'var(--slate-600)' }}>
                {vehicle.description}
              </p>

              <div className="grid-2" style={{ gap: 12 }}>
                <div className="alert-info">
                  <Gauge size={16} />
                  <span className="tabular">
                    Odometer:{' '}
                    <strong>{vehicle.odometerKm.toLocaleString()} km</strong>
                  </span>
                </div>
                <div className="alert-info">
                  <Fuel size={16} />
                  <span className="tabular">
                    {vehicle.fuelType}: <strong>{vehicle.fuelLevel}%</strong>
                  </span>
                </div>
                <div className="alert-info">
                  <Settings2 size={16} />
                  <span>
                    {vehicle.transmission} · {vehicle.powertrain}
                  </span>
                </div>
                <div className="alert-info">
                  <Users size={16} />
                  <span>
                    {vehicle.seats} Seats · {vehicle.efficiency}
                  </span>
                </div>
              </div>

              {vehicle.features.length > 0 && (
                <div>
                  <div
                    style={{
                      fontSize: 13,
                      fontWeight: 600,
                      color: 'var(--slate-700)',
                      marginBottom: 8,
                    }}
                  >
                    Included Features
                  </div>
                  <div className="row-gap">
                    {vehicle.features.map((feat) => (
                      <span key={feat} className="badge badge-active">
                        <CheckCircle2 size={12} /> {feat}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>

            <MobileUnlockPanel
              vehicle={vehicle}
              booking={matchingBooking}
              title="Mobile Car Unlock"
            />
          </div>

          <div className="card stack-md">
            <div className="row-between">
              <div>
                <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                  License Plate · {vehicle.plate}
                </div>
                <div className="row-gap" style={{ alignItems: 'baseline' }}>
                  <span className="price-tag tabular" style={{ fontSize: 28 }}>
                    {formatINR(vehicle.dailyRate)}
                  </span>
                  <span className="price-unit">/ day</span>
                </div>
              </div>
              <span className="badge badge-available">
                <ShieldCheck size={13} /> 200 km/day included
              </span>
            </div>

            <form onSubmit={handleBook} className="stack-md">
              <div className="grid-2">
                <div className="field">
                  <label htmlFor="pickup-location">
                    <span className="row-gap" style={{ gap: 6 }}>
                      <MapPin size={14} /> Pickup Location
                    </span>
                  </label>
                  <select
                    id="pickup-location"
                    className="select"
                    value={activePickupLocation}
                    onChange={(e) => setPickupLocation(e.target.value)}
                  >
                    {locationOptions.map((hub) => (
                      <option key={hub} value={hub}>
                        {hub}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="field">
                  <label htmlFor="return-location">
                    <span className="row-gap" style={{ gap: 6 }}>
                      <MapPin size={14} /> Return Location
                    </span>
                  </label>
                  <select
                    id="return-location"
                    className="select"
                    value={activeReturnLocation}
                    onChange={(e) => setReturnLocation(e.target.value)}
                  >
                    {locationOptions.map((hub) => (
                      <option key={hub} value={hub}>
                        {hub}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid-2">
                <div className="field">
                  <label htmlFor="pickup-date">
                    <span className="row-gap" style={{ gap: 6 }}>
                      <Calendar size={14} /> Pickup Date
                    </span>
                  </label>
                  <input
                    id="pickup-date"
                    type="date"
                    className="input tabular"
                    value={pickupDate}
                    onChange={(e) => setPickupDate(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="pickup-time">
                    <span className="row-gap" style={{ gap: 6 }}>
                      <Clock size={14} /> Pickup Time
                    </span>
                  </label>
                  <input
                    id="pickup-time"
                    type="time"
                    className="input tabular"
                    value={pickupTime}
                    onChange={(e) => setPickupTime(e.target.value)}
                  />
                </div>
              </div>

              <div className="grid-2">
                <div className="field">
                  <label htmlFor="return-date">
                    <span className="row-gap" style={{ gap: 6 }}>
                      <Calendar size={14} /> Return Date
                    </span>
                  </label>
                  <input
                    id="return-date"
                    type="date"
                    className="input tabular"
                    value={returnDate}
                    onChange={(e) => setReturnDate(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="return-time">
                    <span className="row-gap" style={{ gap: 6 }}>
                      <Clock size={14} /> Return Time
                    </span>
                  </label>
                  <input
                    id="return-time"
                    type="time"
                    className="input tabular"
                    value={returnTime}
                    onChange={(e) => setReturnTime(e.target.value)}
                  />
                </div>
              </div>

              {error && <div className="alert-error">{error}</div>}

              <div className="field">
                <label htmlFor="booking-payment-method">Payment Option</label>
                <select
                  id="booking-payment-method"
                  className="select"
                  value={paymentMethod}
                  onChange={(e) => setPaymentMethod(e.target.value)}
                >
                  <option value="Pay at Pickup">
                    Pay at Pickup (Status: Pending until vehicle handover)
                  </option>
                  <option value="Demo UPI">
                    Demo UPI Payment (Demo Payment – No Real Money Transferred)
                  </option>
                </select>
                <span style={{ fontSize: 11, color: 'var(--slate-500)' }}>
                  {paymentMethod === 'Demo UPI'
                    ? 'You will be taken to the Demo UPI simulator after booking creation.'
                    : 'Rental payment stays Pending until paid at pickup.'}
                </span>
              </div>

              <div
                style={{
                  padding: 14,
                  borderRadius: 10,
                  background: 'var(--slate-50)',
                  border: '1px solid var(--slate-200)',
                }}
                className="stack-sm"
              >
                <div className="row-between" style={{ fontSize: 14 }}>
                  <span>
                    Rental Subtotal ({dayCount} {dayCount === 1 ? 'day' : 'days'}{' '}
                    × {formatINR(vehicle.dailyRate)})
                  </span>
                  <strong className="tabular">
                    {dayCount > 0 ? formatINR(quote.subtotalAmount) : '—'}
                  </strong>
                </div>
                <div className="row-between" style={{ fontSize: 14 }}>
                  <span>GST (18%)</span>
                  <strong className="tabular">
                    {dayCount > 0 ? formatINR(quote.taxAmount) : '—'}
                  </strong>
                </div>
                <div className="row-between" style={{ fontSize: 14 }}>
                  <span>Refundable Security Deposit</span>
                  <strong className="tabular">{formatINR(quote.depositAmount)}</strong>
                </div>
                <div
                  className="row-between"
                  style={{
                    borderTop: '1px solid var(--slate-200)',
                    paddingTop: 10,
                    fontSize: 16,
                  }}
                >
                  <strong>Estimated Payable Total</strong>
                  <strong className="tabular" style={{ color: 'var(--navy-900)' }}>
                    {dayCount > 0 ? formatINR(quote.totalAmount) : '—'}
                  </strong>
                </div>
                <span style={{ fontSize: 11, color: 'var(--slate-500)' }}>
                  Final INR price, 18% GST, and overlap checks are verified by FastAPI on submission.
                </span>
              </div>

              <button
                type="submit"
                className="btn btn-primary"
                disabled={!canBook || submitting}
                style={{ width: '100%' }}
              >
                {submitting
                  ? 'Creating Booking...'
                  : canBook
                    ? paymentMethod === 'Demo UPI'
                      ? 'Confirm Booking & Continue to Demo UPI Payment'
                      : 'Confirm Booking (Pay at Pickup) & Start Pickup Inspection'
                    : `Unavailable (${vehicle.status})`}
              </button>
            </form>
          </div>
        </div>
      </div>
    </AppLayout>
  )
}
