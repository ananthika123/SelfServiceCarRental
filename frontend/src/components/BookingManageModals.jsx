import { AlertTriangle, Calendar, Clock, MapPin, ShieldCheck, X } from 'lucide-react'
import { useMemo, useState } from 'react'
import { RENTAL_HUBS } from '../data/mockData'
import { useRental } from '../context/useRental'
import { computeBookingQuoteINR, formatINR } from '../utils/currency'
import { parseBookingISTTimestamp } from '../utils/datetime'

const CANCEL_REASONS = [
  'Travel dates or schedule changed',
  'Need a different vehicle category',
  'Flight or arrival delayed',
  'Plans cancelled',
]

export function EditBookingModal({ booking, vehicle, onClose }) {
  const { updateBooking, hasBookingPickupStarted } = useRental()

  const locationOptions = useMemo(
    () =>
      Array.from(
        new Set([
          booking.pickupLocation || booking.pickupHub,
          booking.returnLocation || booking.pickupHub,
          vehicle?.hub,
          ...RENTAL_HUBS,
        ].filter(Boolean)),
      ),
    [booking, vehicle],
  )

  const [pickupDate, setPickupDate] = useState(booking.pickupDate || '')
  const [returnDate, setReturnDate] = useState(booking.returnDate || '')
  const [pickupTime, setPickupTime] = useState(booking.pickupTime || '10:00')
  const [returnTime, setReturnTime] = useState(booking.returnTime || '10:00')
  const [pickupLocation, setPickupLocation] = useState(
    booking.pickupLocation || booking.pickupHub || locationOptions[0] || '',
  )
  const [returnLocation, setReturnLocation] = useState(
    booking.returnLocation || booking.pickupLocation || booking.pickupHub || locationOptions[0] || '',
  )
  const [confirmStep, setConfirmStep] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  const startMs = parseBookingISTTimestamp(pickupDate, pickupTime || '10:00')
  const endMs = parseBookingISTTimestamp(returnDate, returnTime || '10:00')
  const isValidInterval = Number.isFinite(startMs) && Number.isFinite(endMs) && endMs > startMs
  const pickupStarted = hasBookingPickupStarted(booking)
  const modificationBlocked =
    booking.status !== 'Reserved' || Boolean(booking.isUnlocked) || pickupStarted
  const calculatedDays = isValidInterval
    ? Math.max(1, Math.ceil((endMs - startMs) / (1000 * 60 * 60 * 24)))
    : 0

  const quote = useMemo(
    () =>
      computeBookingQuoteINR({
        dailyRate: vehicle?.dailyRate ?? booking.dailyRate,
        days: calculatedDays || booking.days || 1,
        category: vehicle?.category,
        explicitDeposit: vehicle?.depositAmount ?? booking.securityDepositAmount,
      }),
    [vehicle, booking, calculatedDays],
  )

  const handleReviewClick = (e) => {
    e.preventDefault()
    if (modificationBlocked) {
      setError(
        booking.editBlockedReason ||
          'Booking cannot be edited once pickup inspection or unlocking has started.',
      )
      return
    }
    if (!pickupLocation.trim() || !returnLocation.trim()) {
      setError('Please select both pickup hub and return hub.')
      return
    }
    if (!isValidInterval) {
      setError('Return date and time must be strictly after pickup date and time.')
      return
    }
    setError('')
    setConfirmStep(true)
  }

  const handleConfirmSave = async () => {
    setError('')
    setSubmitting(true)
    try {
      await updateBooking(booking.id, {
        pickupDate,
        returnDate,
        pickupTime,
        returnTime,
        pickupLocation,
        returnLocation,
      })
      onClose()
    } catch (err) {
      setConfirmStep(false)
      setError(err.message || 'Unable to save booking updates. Please check availability.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="edit-booking-title">
      <div className="modal-dialog">
        <div className="modal-header">
          <div>
            <h3 id="edit-booking-title">Edit Reservation {booking.bookingCode || booking.id}</h3>
            <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
              {vehicle?.name || booking.vehicleId} · Modifications permitted before digital unlock
            </div>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Close modal">
            <X size={18} />
          </button>
        </div>

        <form onSubmit={handleReviewClick}>
          <div className="modal-body">
            <div className="grid-2">
              <div className="field">
                <label htmlFor="edit-pickup-location">
                  <MapPin size={13} style={{ verticalAlign: '-2px', marginRight: 4 }} />
                  Pickup Hub
                </label>
                <select
                  id="edit-pickup-location"
                  className="select"
                  value={pickupLocation}
                  disabled={confirmStep}
                  onChange={(e) => setPickupLocation(e.target.value)}
                >
                  {locationOptions.map((loc) => (
                    <option key={loc} value={loc}>
                      {loc}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="edit-return-location">
                  <MapPin size={13} style={{ verticalAlign: '-2px', marginRight: 4 }} />
                  Return Hub
                </label>
                <select
                  id="edit-return-location"
                  className="select"
                  value={returnLocation}
                  disabled={confirmStep}
                  onChange={(e) => setReturnLocation(e.target.value)}
                >
                  {locationOptions.map((loc) => (
                    <option key={loc} value={loc}>
                      {loc}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid-2">
              <div className="field">
                <label htmlFor="edit-pickup-date">
                  <Calendar size={13} style={{ verticalAlign: '-2px', marginRight: 4 }} />
                  Pickup Date
                </label>
                <input
                  id="edit-pickup-date"
                  type="date"
                  className="input tabular"
                  value={pickupDate}
                  disabled={confirmStep}
                  onChange={(e) => setPickupDate(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="edit-pickup-time">
                  <Clock size={13} style={{ verticalAlign: '-2px', marginRight: 4 }} />
                  Pickup Time
                </label>
                <input
                  id="edit-pickup-time"
                  type="time"
                  className="input tabular"
                  value={pickupTime}
                  disabled={confirmStep}
                  onChange={(e) => setPickupTime(e.target.value)}
                />
              </div>
            </div>

            <div className="grid-2">
              <div className="field">
                <label htmlFor="edit-return-date">
                  <Calendar size={13} style={{ verticalAlign: '-2px', marginRight: 4 }} />
                  Return Date
                </label>
                <input
                  id="edit-return-date"
                  type="date"
                  className="input tabular"
                  value={returnDate}
                  disabled={confirmStep}
                  onChange={(e) => setReturnDate(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="edit-return-time">
                  <Clock size={13} style={{ verticalAlign: '-2px', marginRight: 4 }} />
                  Return Time
                </label>
                <input
                  id="edit-return-time"
                  type="time"
                  className="input tabular"
                  value={returnTime}
                  disabled={confirmStep}
                  onChange={(e) => setReturnTime(e.target.value)}
                />
              </div>
            </div>

            <div className="quote-summary-box">
              <div className="row-between">
                <span>
                  Rental Subtotal ({isValidInterval ? quote.days : 0}{' '}
                  {quote.days === 1 ? 'day' : 'days'} × {formatINR(quote.dailyRate)})
                </span>
                <strong className="tabular">{isValidInterval ? formatINR(quote.subtotalAmount) : '—'}</strong>
              </div>
              <div className="row-between">
                <span>GST Tax (18%)</span>
                <strong className="tabular">{isValidInterval ? formatINR(quote.taxAmount) : '—'}</strong>
              </div>
              <div className="row-between">
                <span>Refundable Security Deposit</span>
                <strong className="tabular">{formatINR(quote.depositAmount)}</strong>
              </div>
              <div
                className="row-between"
                style={{ borderTop: '1px solid var(--slate-200)', paddingTop: 8, fontSize: 15 }}
              >
                <strong>Updated Booking Total</strong>
                <strong className="tabular" style={{ color: 'var(--navy-900)' }}>
                  {isValidInterval ? formatINR(quote.totalAmount) : '—'}
                </strong>
              </div>
            </div>

            {confirmStep && (
              <div className="alert-info">
                <ShieldCheck size={16} />
                <span>
                  Please confirm these updated pickup/return dates and INR total of{' '}
                  <strong>{formatINR(quote.totalAmount)}</strong>. Availability will be re-validated on save.
                </span>
              </div>
            )}

            {error && <div className="alert-error">{error}</div>}
          </div>

          <div className="modal-footer">
            {!confirmStep ? (
              <>
                <button type="button" className="btn btn-secondary btn-sm" onClick={onClose}>
                  Close
                </button>
                <button
                  type="submit"
                  className="btn btn-primary btn-sm"
                  disabled={!isValidInterval}
                >
                  Review &amp; Confirm Changes
                </button>
              </>
            ) : (
              <>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => setConfirmStep(false)}
                  disabled={submitting}
                >
                  Back to Edit
                </button>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={handleConfirmSave}
                  disabled={submitting}
                >
                  {submitting ? 'Saving Changes...' : 'Confirm & Save Booking'}
                </button>
              </>
            )}
          </div>
        </form>
      </div>
    </div>
  )
}

export function CancelBookingModal({ booking, vehicle, onClose }) {
  const { cancelBooking } = useRental()
  const [selectedReason, setSelectedReason] = useState(CANCEL_REASONS[0])
  const [customNote, setCustomNote] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  const handleConfirmCancel = async () => {
    setError('')
    setSubmitting(true)
    const reasonText = customNote.trim()
      ? `${selectedReason}: ${customNote.trim()}`
      : selectedReason
    try {
      await cancelBooking(booking.id, reasonText)
      onClose()
    } catch (err) {
      setError(err.message || 'Unable to cancel booking.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="cancel-booking-title">
      <div className="modal-dialog">
        <div className="modal-header">
          <div>
            <h3 id="cancel-booking-title">Cancel Reservation {booking.bookingCode || booking.id}</h3>
            <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
              {vehicle?.name || booking.vehicleId} · Pre-unlock cancellation
            </div>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Close modal">
            <X size={18} />
          </button>
        </div>

        <div className="modal-body">
          <div className="lockout-banner" style={{ background: '#fef2f2', borderColor: '#fca5a5', color: '#991b1b' }}>
            <div className="row-gap" style={{ alignItems: 'flex-start' }}>
              <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <strong>What happens when you cancel:</strong>
                <div style={{ marginTop: 4 }}>
                  This reservation will be permanently marked <strong>Cancelled</strong>, mobile unlock
                  and pickup inspection actions will be disabled, and the vehicle will be released back
                  to available fleet inventory.
                </div>
              </div>
            </div>
          </div>

          <div className="field">
            <label htmlFor="cancel-reason-select">Cancellation Reason</label>
            <select
              id="cancel-reason-select"
              className="select"
              value={selectedReason}
              onChange={(e) => setSelectedReason(e.target.value)}
            >
              {CANCEL_REASONS.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </div>

          <div className="field">
            <label htmlFor="cancel-note">Additional Notes (Optional)</label>
            <textarea
              id="cancel-note"
              className="textarea"
              rows={2}
              placeholder="Optional note for your cancellation audit record..."
              value={customNote}
              onChange={(e) => setCustomNote(e.target.value)}
            />
          </div>

          {error && <div className="alert-error">{error}</div>}
        </div>

        <div className="modal-footer">
          <button type="button" className="btn btn-secondary btn-sm" onClick={onClose} disabled={submitting}>
            Keep Reservation
          </button>
          <button
            type="button"
            className="btn btn-danger btn-sm"
            onClick={handleConfirmCancel}
            disabled={submitting}
          >
            {submitting ? 'Cancelling...' : 'Confirm Cancellation'}
          </button>
        </div>
      </div>
    </div>
  )
}
