import {
  Calendar,
  ClipboardCheck,
  CreditCard,
  Edit3,
  FileText,
  KeyRound,
  Lock,
  MapPin,
  PhoneCall,
  XCircle,
} from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { AppLayout } from '../components/AppLayout'
import { CancelBookingModal, EditBookingModal } from '../components/BookingManageModals'
import { StatusBadge } from '../components/StatusBadge'
import { useRental } from '../context/useRental'
import { computeBookingQuoteINR, formatINR } from '../utils/currency'
import { formatIST } from '../utils/datetime'

const FILTERS = ['All', 'Reserved', 'Active', 'Completed', 'Cancelled']

export function BookingsPage() {
  const {
    bookings,
    vehicles,
    dataLoading,
    showToast,
    hasBookingPickupStarted,
  } = useRental()
  const [filter, setFilter] = useState('All')
  const [editingTarget, setEditingTarget] = useState(null)
  const [cancellingTarget, setCancellingTarget] = useState(null)

  const filteredBookings = bookings.filter((booking) =>
    filter === 'All' ? true : booking.status === filter,
  )

  return (
    <AppLayout
      title="My Bookings"
      subtitle="Manage reservations, modify pre-unlock trips, or launch contactless pickup & return."
    >
      <div className="stack-lg">
        <div className="row-between" style={{ gap: 12, flexWrap: 'wrap' }}>
          <div className="row-gap" style={{ flexWrap: 'wrap' }}>
            {FILTERS.map((item) => (
              <button
                key={item}
                type="button"
                className={`btn btn-sm ${filter === item ? 'btn-navy' : 'btn-secondary'}`}
                onClick={() => setFilter(item)}
              >
                {item}
              </button>
            ))}
          </div>

          <Link to="/vehicles" className="btn btn-primary btn-sm">
            + New Vehicle Booking
          </Link>
        </div>

        {dataLoading && bookings.length === 0 ? (
          <div className="card" style={{ textAlign: 'center', padding: 40 }}>
            Loading your bookings...
          </div>
        ) : filteredBookings.length === 0 ? (
          <div className="card" style={{ textAlign: 'center', padding: 40 }}>
            <h3 style={{ margin: '0 0 8px', color: 'var(--navy-900)' }}>
              No bookings in &ldquo;{filter}&rdquo;
            </h3>
            <p style={{ margin: '0 0 18px', color: 'var(--slate-500)' }}>
              Browse available vehicles to create a new reservation.
            </p>
            <Link to="/vehicles" className="btn btn-primary">
              Browse Vehicles
            </Link>
          </div>
        ) : (
          <div className="stack-md">
            {filteredBookings.map((booking) => {
              const vehicle = vehicles.find((v) => v.id === booking.vehicleId)
              const quote = computeBookingQuoteINR({
                dailyRate: booking.dailyRate,
                days: booking.days,
                category: vehicle?.category,
                explicitDeposit: booking.securityDepositAmount,
              })
              const payableDisplay = booking.receipt
                ? booking.receipt.totalAmount
                : (booking.estimatedTotal ?? quote.totalAmount)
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
                    ? 'Editing and cancellation are disabled after the vehicle has been unlocked.'
                    : pickupStarted
                      ? 'Editing and cancellation are disabled once pickup inspection has started.'
                      : booking.status === 'Cancelled'
                        ? ''
                        : `Editing and cancellation are only available while status is Reserved (current: ${booking.status}).`)

              return (
                <article key={booking.id} className="card stack-sm">
                  <div className="row-between" style={{ alignItems: 'center', gap: 16, flexWrap: 'wrap' }}>
                    <div className="row-gap" style={{ gap: 16, flex: '1 1 320px', minWidth: 0 }}>
                      {vehicle && (
                        <img
                          src={vehicle.image}
                          alt={vehicle.name}
                          style={{
                            width: 132,
                            height: 86,
                            objectFit: 'cover',
                            borderRadius: 10,
                            border: '1px solid var(--slate-200)',
                            flexShrink: 0,
                          }}
                        />
                      )}
                      <div className="stack-sm" style={{ gap: 6, minWidth: 0 }}>
                        <div className="row-gap" style={{ flexWrap: 'wrap' }}>
                          <StatusBadge status={booking.status} />
                          <StatusBadge status={booking.paymentStatus || 'Pending'} />
                          <span className="badge" style={{ background: 'var(--slate-100)', color: 'var(--slate-700)' }}>
                            {booking.paymentMethod || 'Pay at Pickup'}
                          </span>
                          {booking.isUnlocked && booking.status === 'Reserved' && (
                            <span className="badge badge-active">Unlocked</span>
                          )}
                          <span
                            className="tabular"
                            style={{
                              fontSize: 12,
                              fontWeight: 600,
                              color: 'var(--slate-500)',
                            }}
                          >
                            {booking.bookingCode || booking.id}
                          </span>
                          <span
                            className="tabular"
                            style={{
                              fontSize: 12,
                              color: 'var(--blue-600)',
                              fontWeight: 600,
                            }}
                          >
                            <KeyRound
                              size={12}
                              style={{ verticalAlign: '-1px', marginRight: 3 }}
                            />
                            {booking.pickupCode}
                          </span>
                        </div>

                        <h3
                          style={{
                            margin: 0,
                            fontSize: 18,
                            color: 'var(--navy-900)',
                          }}
                        >
                          {vehicle?.name || booking.vehicleId}
                        </h3>

                        <div className="vehicle-meta-row">
                          <span className="vehicle-meta-item tabular">
                            <Calendar size={14} /> {booking.pickupDate}{' '}
                            {booking.pickupTime || '10:00'} →{' '}
                            {booking.returnDate}{' '}
                            {booking.returnTime || '10:00'} ({booking.days} days)
                          </span>
                          <span className="vehicle-meta-item">
                            <MapPin size={14} />{' '}
                            {booking.pickupLocation || booking.pickupHub} →{' '}
                            {booking.returnLocation || booking.pickupHub}
                          </span>
                        </div>
                      </div>
                    </div>

                    <div
                      className="stack-sm"
                      style={{ alignItems: 'flex-end', minWidth: 210, flex: '0 1 auto' }}
                    >
                      <div style={{ textAlign: 'right' }}>
                        <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                          {booking.receipt ? 'Final Receipt Total' : 'Estimated Payable (incl. GST)'}
                        </div>
                        <div
                          className="tabular"
                          style={{
                            fontSize: 22,
                            fontWeight: 700,
                            color: 'var(--navy-900)',
                          }}
                        >
                          {formatINR(payableDisplay)}
                        </div>
                      </div>

                      <div className="row-gap" style={{ flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                        <Link
                          to={`/bookings/${booking.id}`}
                          className="btn btn-secondary btn-sm"
                        >
                          View Booking
                        </Link>
                        {booking.status !== 'Cancelled' && (
                          <Link
                            to={`/bookings/${booking.id}/payment`}
                            className="btn btn-secondary btn-sm"
                          >
                            <CreditCard size={14} />{' '}
                            {booking.paymentStatus === 'Successful' ? 'Payment' : 'Pay Now'}
                          </Link>
                        )}
                        {canEditBooking ? (
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => setEditingTarget({ booking, vehicle })}
                          >
                            <Edit3 size={14} /> Edit Booking
                          </button>
                        ) : (
                          booking.status !== 'Cancelled' && (
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              disabled
                              title={blockedReason}
                            >
                              <Lock size={14} /> Edit Locked
                            </button>
                          )
                        )}
                        {canCancelBooking ? (
                          <button
                            type="button"
                            className="btn btn-danger-outline btn-sm"
                            onClick={() => setCancellingTarget({ booking, vehicle })}
                          >
                            <XCircle size={14} /> Cancel Booking
                          </button>
                        ) : (
                          booking.status !== 'Cancelled' && (
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              disabled
                              title={blockedReason}
                            >
                              <Lock size={14} /> Cancel Locked
                            </button>
                          )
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
                        {booking.status === 'Completed' && (
                          <Link
                            to={`/bookings/${booking.id}/receipt`}
                            className="btn btn-secondary btn-sm"
                          >
                            <FileText size={15} /> Digital Return Receipt
                          </Link>
                        )}
                      </div>
                    </div>
                  </div>

                  {!canModifyReservation && blockedReason && booking.status !== 'Cancelled' && (
                    <div className="lockout-banner">
                      <div className="row-gap">
                        <Lock size={15} style={{ flexShrink: 0 }} />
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

                  {booking.status === 'Cancelled' && booking.cancellationReason && (
                    <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                      Cancelled{' '}
                      {booking.cancelledAt
                        ? `on ${formatIST(booking.cancelledAt)} · `
                        : '· '}
                      Reason: {booking.cancellationReason}
                    </div>
                  )}
                </article>
              )
            })}
          </div>
        )}
      </div>

      {editingTarget && (
        <EditBookingModal
          booking={editingTarget.booking}
          vehicle={editingTarget.vehicle}
          onClose={() => setEditingTarget(null)}
        />
      )}

      {cancellingTarget && (
        <CancelBookingModal
          booking={cancellingTarget.booking}
          vehicle={cancellingTarget.vehicle}
          onClose={() => setCancellingTarget(null)}
        />
      )}
    </AppLayout>
  )
}
