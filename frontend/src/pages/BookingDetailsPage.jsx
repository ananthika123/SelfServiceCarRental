import {
  ArrowLeft,
  Calendar,
  ClipboardCheck,
  CreditCard,
  Edit3,
  FileText,
  KeyRound,
  Lock,
  MapPin,
  PhoneCall,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { AppLayout } from '../components/AppLayout'
import { CancelBookingModal, EditBookingModal } from '../components/BookingManageModals'
import { MobileUnlockPanel } from '../components/MobileUnlockPanel'
import { StatusBadge } from '../components/StatusBadge'
import { useRental } from '../context/useRental'
import { INSPECTION_SIDES } from '../data/mockData'
import { PRICING_CONFIG, computeBookingQuoteINR, formatINR } from '../utils/currency'
import { formatIST } from '../utils/datetime'

export function BookingDetailsPage() {
  const { bookingId } = useParams()
  const { bookings, vehicles, payments, showToast, hasBookingPickupStarted } = useRental()
  const [showEditModal, setShowEditModal] = useState(false)
  const [showCancelModal, setShowCancelModal] = useState(false)

  const booking = bookings.find(
    (b) => b.id === bookingId || b.bookingCode === bookingId,
  )
  const vehicle = booking
    ? vehicles.find((v) => v.id === booking.vehicleId)
    : null

  if (!booking) {
    return (
      <AppLayout title="Booking Details">
        <div className="card stack-md">
          <h2 style={{ margin: 0, color: 'var(--navy-900)' }}>
            Booking not found
          </h2>
          <Link
            to="/bookings"
            className="btn btn-primary"
            style={{ width: 'fit-content' }}
          >
            Back to My Bookings
          </Link>
        </div>
      </AppLayout>
    )
  }

  const pickupStarted = hasBookingPickupStarted(booking)
  const canModifyReservation =
    booking.status === 'Reserved' &&
    !booking.isUnlocked &&
    !pickupStarted &&
    booking.canEdit !== false &&
    booking.canCancel !== false
  const canEditBooking = canModifyReservation
  const canCancelBooking = canModifyReservation
  const blockedReason = canModifyReservation
    ? ''
    : booking.editBlockedReason ||
      (booking.isUnlocked
        ? 'Editing and cancellation are locked once the vehicle has been unlocked. Please contact FleetPass Support for assistance.'
        : pickupStarted
          ? 'Editing and cancellation are disabled once pickup inspection has started. Please contact FleetPass Support for assistance.'
          : booking.status === 'Cancelled'
            ? 'This reservation has been cancelled.'
            : `Editing and cancellation are disabled while status is ${booking.status}.`)

  const totalAmount =
    booking.estimatedTotal ?? Number(booking.days || 1) * Number(booking.dailyRate || 0)
  const linkedPayment =
    payments.find((p) => p.booking_id === booking.id) || booking.payment || null
  const quote = computeBookingQuoteINR({
    dailyRate: booking.dailyRate,
    days: booking.days,
    category: vehicle?.category,
    explicitDeposit: booking.securityDepositAmount,
  })
  const baseRentalAmount = booking.subtotalAmount ?? quote.subtotalAmount
  const gstTaxAmount = booking.taxAmount ?? quote.taxAmount
  const depositAmount =
    linkedPayment?.security_deposit_amount ??
    booking.securityDepositAmount ??
    PRICING_CONFIG.defaultDeposit
  const effectivePaymentMethod =
    linkedPayment?.payment_method || booking.paymentMethod || 'Pay at Pickup'
  const effectivePaymentStatus =
    linkedPayment?.payment_status || booking.paymentStatus || 'Pending'
  const effectiveTxRef =
    linkedPayment?.transaction_reference || booking.transactionReference || 'Pending'

  return (
    <AppLayout
      title={`Booking ${booking.bookingCode || booking.id}`}
      subtitle={`${vehicle?.name || booking.vehicleId} · ${booking.lifecycleStage || booking.status}`}
    >
      <div className="stack-lg">
        <div className="row-between" style={{ gap: 12, flexWrap: 'wrap' }}>
          <Link to="/bookings" className="btn btn-ghost btn-sm">
            <ArrowLeft size={15} /> Back to My Bookings
          </Link>
          <div className="row-gap" style={{ flexWrap: 'wrap' }}>
            {canEditBooking ? (
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setShowEditModal(true)}
              >
                <Edit3 size={14} /> Edit Booking
              </button>
            ) : (
              booking.status !== 'Cancelled' && (
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled
                  title={
                    booking.editBlockedReason ||
                    'Editing disabled after vehicle unlock'
                  }
                >
                  <Lock size={14} /> Edit Locked
                </button>
              )
            )}
            {canCancelBooking ? (
              <button
                type="button"
                className="btn btn-danger-outline btn-sm"
                onClick={() => setShowCancelModal(true)}
              >
                <XCircle size={14} /> Cancel Booking
              </button>
            ) : (
              booking.status !== 'Cancelled' && (
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled
                  title={
                    booking.editBlockedReason ||
                    'Cancellation disabled after vehicle unlock'
                  }
                >
                  <Lock size={14} /> Cancel Locked
                </button>
              )
            )}
            {(booking.status === 'Reserved' || booking.status === 'Active') && (
              <Link
                to={`/bookings/${booking.id}/unlock`}
                className="btn btn-secondary btn-sm"
              >
                <KeyRound size={15} /> Bay &amp; Digital Unlock
              </Link>
            )}
            {booking.status !== 'Cancelled' && (
              <Link
                to={`/bookings/${booking.id}/payment`}
                className="btn btn-secondary btn-sm"
              >
                <CreditCard size={15} />{' '}
                {booking.paymentStatus === 'Successful' ? 'Payment Details' : 'Payment & Demo UPI'}
              </Link>
            )}
            {booking.status === 'Reserved' && (
              <Link
                to={`/bookings/${booking.id}/pickup-inspection`}
                className="btn btn-primary btn-sm"
              >
                <ClipboardCheck size={15} /> Start Pickup Inspection
              </Link>
            )}
            {booking.status === 'Active' && (
              <Link
                to={`/bookings/${booking.id}/return-inspection`}
                className="btn btn-navy btn-sm"
              >
                <ClipboardCheck size={15} /> Start Return Inspection
              </Link>
            )}
            {booking.returnInspection && (
              <Link
                to={`/bookings/${booking.id}/ai-comparison`}
                className="btn btn-secondary btn-sm"
              >
                <ShieldCheck size={15} /> AI Visual Diff
              </Link>
            )}
            {booking.receipt && (
              <Link
                to={`/bookings/${booking.id}/receipt`}
                className="btn btn-secondary btn-sm"
              >
                <FileText size={15} /> View Digital Receipt
              </Link>
            )}
          </div>
        </div>

            {!canEditBooking && booking.status !== 'Cancelled' && (
          <div className="lockout-banner">
            <div className="row-gap">
              <Lock size={16} style={{ flexShrink: 0 }} />
              <span>{blockedReason}</span>
            </div>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() =>
                showToast('FleetPass 24x7 Support: +91 80-4568-9000 · support@fleetpass.in')
              }
            >
              <PhoneCall size={14} /> Contact Support
            </button>
          </div>
        )}

        {booking.status === 'Cancelled' && (
          <div className="alert-error">
            <XCircle size={16} />
            <span>
              Reservation cancelled
              {booking.cancelledAt
                ? ` on ${formatIST(booking.cancelledAt)}`
                : ''}
              {booking.cancellationReason ? ` — ${booking.cancellationReason}` : '.'}
            </span>
          </div>
        )}

        <section className="card stack-md">
          <div className="row-between" style={{ flexWrap: 'wrap', gap: 12 }}>
            <div className="row-gap" style={{ flexWrap: 'wrap' }}>
              <StatusBadge status={booking.status} />
              <StatusBadge status={booking.paymentStatus || 'Pending'} />
              <span className="badge" style={{ background: 'var(--slate-100)', color: 'var(--slate-700)' }}>
                {booking.paymentMethod || 'Pay at Pickup'}
              </span>
              {booking.isUnlocked && (
                <span className="badge badge-available">Vehicle Unlocked</span>
              )}
              <span className="badge badge-active tabular">
                <KeyRound size={12} /> Code {booking.pickupCode}
              </span>
            </div>
            <div className="tabular" style={{ fontWeight: 700, fontSize: 20, color: 'var(--navy-900)' }}>
              {formatINR(totalAmount)}
            </div>
          </div>

          <div className="grid-3">
            <div>
              <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                Pickup Details
              </div>
              <div className="row-gap" style={{ fontWeight: 700, fontSize: 14 }}>
                <MapPin size={14} /> {booking.pickupLocation || booking.pickupHub}
              </div>
              <div className="row-gap tabular" style={{ fontSize: 13, color: 'var(--slate-600)' }}>
                <Calendar size={14} /> {booking.pickupDate} · {booking.pickupTime || '10:00'}
              </div>
            </div>

            <div>
              <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                Return Details
              </div>
              <div className="row-gap" style={{ fontWeight: 700, fontSize: 14 }}>
                <MapPin size={14} /> {booking.returnLocation || booking.pickupHub}
              </div>
              <div className="row-gap tabular" style={{ fontSize: 13, color: 'var(--slate-600)' }}>
                <Calendar size={14} /> {booking.returnDate} · {booking.returnTime || '10:00'}
              </div>
            </div>

            <div>
              <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                Rate &amp; Deposit Breakdown
              </div>
              <div className="tabular" style={{ fontWeight: 700, fontSize: 14 }}>
                {booking.days} days × {formatINR(booking.dailyRate)}/day
                {booking.taxAmount > 0 ? ` + ${formatINR(booking.taxAmount)} GST` : ''}
              </div>
              <div className="row-gap tabular" style={{ fontSize: 13, color: 'var(--slate-600)' }}>
                <ShieldCheck size={14} /> Deposit (Refundable &amp; Separate):{' '}
                {formatINR(booking.securityDepositAmount ?? PRICING_CONFIG.defaultDeposit)}
              </div>
              <div style={{ fontSize: 12, color: 'var(--slate-500)', marginTop: 4 }}>
                Payment: <strong>{booking.paymentMethod || 'Pay at Pickup'}</strong> ·{' '}
                <strong>{booking.paymentStatus || 'Pending'}</strong>
                {booking.transactionReference ? ` · Ref ${booking.transactionReference}` : ''}
              </div>
            </div>
          </div>
        </section>

        <section className="grid-2" style={{ alignItems: 'start' }}>
          <div className="card stack-md">
            <div className="row-between">
              <h2 style={{ margin: 0, fontSize: 17, color: 'var(--navy-900)' }}>
                INR Price Breakdown
              </h2>
              <span className="tabular" style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                {booking.days} {booking.days === 1 ? 'day' : 'days'} @ {formatINR(booking.dailyRate)}/day
              </span>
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
                <strong className="tabular">{formatINR(booking.dailyRate)}/day</strong>
              </div>
              <div className="row-between" style={{ fontSize: 14 }}>
                <span>Number of Rental Days</span>
                <strong className="tabular">{booking.days}</strong>
              </div>
              <div className="row-between" style={{ fontSize: 14 }}>
                <span>Base Rental Amount</span>
                <strong className="tabular">{formatINR(baseRentalAmount, { decimals: 2 })}</strong>
              </div>
              <div className="row-between" style={{ fontSize: 14 }}>
                <span>GST (18%)</span>
                <strong className="tabular">{formatINR(gstTaxAmount, { decimals: 2 })}</strong>
              </div>
              <div
                className="row-between"
                style={{ borderTop: '1px solid var(--slate-200)', paddingTop: 8, fontSize: 16 }}
              >
                <strong>Final Payable Amount</strong>
                <strong className="tabular" style={{ color: 'var(--navy-900)' }}>
                  {formatINR(booking.receipt?.totalAmount ?? totalAmount, { decimals: 2 })}
                </strong>
              </div>
              <div className="row-between" style={{ fontSize: 13, color: 'var(--slate-600)' }}>
                <span>Refundable Security Deposit (Separate)</span>
                <strong className="tabular">{formatINR(depositAmount)}</strong>
              </div>
            </div>
          </div>

          <div className="card stack-md">
            <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
              <h2 style={{ margin: 0, fontSize: 17, color: 'var(--navy-900)' }}>
                Payment History &amp; Settlement
              </h2>
              <StatusBadge status={effectivePaymentStatus} />
            </div>
            <div className="stack-sm" style={{ fontSize: 13, color: 'var(--slate-600)' }}>
              <div className="row-between">
                <span>Payment Method</span>
                <strong>{effectivePaymentMethod}</strong>
              </div>
              <div className="row-between">
                <span>Transaction Reference</span>
                <strong className="tabular">{effectiveTxRef}</strong>
              </div>
              {linkedPayment?.upi_id && (
                <div className="row-between">
                  <span>Demo UPI ID</span>
                  <strong>{linkedPayment.upi_id}</strong>
                </div>
              )}
              {linkedPayment?.paid_at && (
                <div className="row-between">
                  <span>Settled At (IST)</span>
                  <strong className="tabular">{formatIST(linkedPayment.paid_at)}</strong>
                </div>
              )}
              {linkedPayment?.notes && (
                <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                  {linkedPayment.notes}
                </div>
              )}
            </div>
            {booking.status !== 'Cancelled' && (
              <Link
                to={`/bookings/${booking.id}/payment`}
                className="btn btn-secondary btn-sm"
                style={{ width: 'fit-content' }}
              >
                <CreditCard size={14} />{' '}
                {effectivePaymentStatus === 'Successful'
                  ? 'View Payment Details'
                  : 'Complete / Switch Payment'}
              </Link>
            )}
          </div>
        </section>

        <MobileUnlockPanel
          vehicle={vehicle}
          booking={booking}
          title="Mobile Car Unlock"
        />

        <section className="grid-2">
          <div className="card stack-md">
            <h2 style={{ margin: 0, fontSize: 17, color: 'var(--navy-900)' }}>
              Pickup Inspection History
            </h2>
            {booking.pickupInspection ? (
              <div className="stack-sm">
                <div className="tabular" style={{ fontSize: 13, color: 'var(--slate-600)' }}>
                  Submitted: {formatIST(booking.pickupInspection.submittedAt)}
                </div>
                <div className="tabular" style={{ fontSize: 14 }}>
                  Odometer: <strong>{booking.pickupInspection.odometerKm.toLocaleString()} km</strong> · Fuel:{' '}
                  <strong>{booking.pickupInspection.fuelLevel}%</strong>
                </div>
                <div style={{ fontSize: 13, color: 'var(--slate-600)' }}>
                  Notes: {booking.pickupInspection.notes || 'None'}
                </div>
                <div className="grid-2" style={{ gap: 10 }}>
                  {INSPECTION_SIDES.map((side) => (
                    <div key={side.key} style={{ fontSize: 11 }}>
                      <img
                        src={booking.pickupInspection.photos?.[side.key]?.preview || vehicle?.image}
                        alt={`Pickup ${side.label}`}
                        style={{ width: '100%', aspectRatio: '16/10', objectFit: 'cover', borderRadius: 8 }}
                      />
                      <div>{side.label}</div>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <p style={{ margin: 0, fontSize: 13, color: 'var(--slate-500)' }}>
                Pickup inspection has not been submitted yet.
              </p>
            )}
          </div>

          <div className="card stack-md">
            <h2 style={{ margin: 0, fontSize: 17, color: 'var(--navy-900)' }}>
              Return Inspection History
            </h2>
            {booking.returnInspection ? (
              <div className="stack-sm">
                <div className="tabular" style={{ fontSize: 13, color: 'var(--slate-600)' }}>
                  Submitted: {formatIST(booking.returnInspection.submittedAt)}
                </div>
                <div className="tabular" style={{ fontSize: 14 }}>
                  Odometer: <strong>{booking.returnInspection.odometerKm.toLocaleString()} km</strong> · Fuel:{' '}
                  <strong>{booking.returnInspection.fuelLevel}%</strong>
                </div>
                <div style={{ fontSize: 13, color: 'var(--slate-600)' }}>
                  Damage Reported: <strong>{booking.returnInspection.damageReported ? booking.returnInspection.damageSeverity : 'No'}</strong> · Notes:{' '}
                  {booking.returnInspection.notes || 'None'}
                </div>
                <div className="grid-2" style={{ gap: 10 }}>
                  {INSPECTION_SIDES.map((side) => (
                    <div key={side.key} style={{ fontSize: 11 }}>
                      <img
                        src={booking.returnInspection.photos?.[side.key]?.preview || vehicle?.image}
                        alt={`Return ${side.label}`}
                        style={{ width: '100%', aspectRatio: '16/10', objectFit: 'cover', borderRadius: 8 }}
                      />
                      <div>{side.label}</div>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <p style={{ margin: 0, fontSize: 13, color: 'var(--slate-500)' }}>
                Return inspection pending vehicle drop-off.
              </p>
            )}
          </div>
        </section>
      </div>

      {showEditModal && (
        <EditBookingModal
          booking={booking}
          vehicle={vehicle}
          onClose={() => setShowEditModal(false)}
        />
      )}

      {showCancelModal && (
        <CancelBookingModal
          booking={booking}
          vehicle={vehicle}
          onClose={() => setShowCancelModal(false)}
        />
      )}
    </AppLayout>
  )
}
