import {
  ArrowRight,
  CalendarCheck,
  CarFront,
  CheckCircle2,
  ClipboardCheck,
  FileText,
  KeyRound,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { AppLayout } from '../components/AppLayout'
import { StatCard } from '../components/StatCard'
import { StatusBadge } from '../components/StatusBadge'
import { useRental } from '../context/useRental'

export function CustomerDashboardPage() {
  const { user, vehicles, bookings } = useRental()

  const activeBooking = bookings.find((b) => b.status === 'Active')
  const reservedBooking = bookings.find((b) => b.status === 'Reserved')
  const focusBooking = activeBooking || reservedBooking
  const focusVehicle = focusBooking
    ? vehicles.find((v) => v.id === focusBooking.vehicleId)
    : null

  const availableCount = vehicles.filter((v) => v.status === 'Available').length
  const completedCount = bookings.filter((b) => b.status === 'Completed').length

  return (
    <AppLayout
      title={`Welcome back, ${user?.name || 'Driver'}`}
      subtitle="Manage your reservations, self-service inspections, and digital return receipts."
    >
      <div className="stack-lg">
        {focusBooking && focusVehicle ? (
          <section className="card-navy">
            <div className="row-between" style={{ alignItems: 'flex-start' }}>
              <div className="stack-sm" style={{ maxWidth: 560 }}>
                <div className="row-gap">
                  <StatusBadge status={focusBooking.status} />
                  <span
                    className="tabular"
                    style={{ fontSize: 13, color: 'rgba(255,255,255,0.72)' }}
                  >
                    Booking {focusBooking.id} · Code {focusBooking.pickupCode}
                  </span>
                </div>
                <h2
                  style={{
                    margin: '4px 0 0',
                    fontSize: 26,
                    letterSpacing: '-0.02em',
                  }}
                >
                  {focusVehicle.name}
                </h2>
                <p
                  style={{
                    margin: 0,
                    fontSize: 14,
                    color: 'rgba(255,255,255,0.78)',
                  }}
                >
                  {focusBooking.status === 'Reserved'
                    ? `Ready for self-service pickup at ${focusBooking.pickupHub}. Complete your 4-side inspection to unlock digital keys.`
                    : `Trip in progress from ${focusBooking.pickupHub}. When you park back at the hub, complete your return inspection and metrics.`}
                </p>

                <div className="row-gap" style={{ marginTop: 8 }}>
                  {focusBooking.status === 'Reserved' ? (
                    <Link
                      to={`/bookings/${focusBooking.id}/pickup-inspection`}
                      className="btn btn-primary"
                    >
                      <ClipboardCheck size={17} /> Start Pickup Inspection
                    </Link>
                  ) : (
                    <Link
                      to={`/bookings/${focusBooking.id}/return-inspection`}
                      className="btn btn-primary"
                    >
                      <ClipboardCheck size={17} /> Start Return Inspection
                    </Link>
                  )}
                  <Link
                    to="/bookings"
                    className="btn btn-secondary"
                    style={{
                      background: 'rgba(255,255,255,0.1)',
                      color: '#fff',
                      borderColor: 'rgba(255,255,255,0.2)',
                    }}
                  >
                    View All Bookings
                  </Link>
                </div>
              </div>

              <img
                src={focusVehicle.image}
                alt={focusVehicle.name}
                style={{
                  width: '100%',
                  maxWidth: 260,
                  height: 155,
                  objectFit: 'cover',
                  borderRadius: 12,
                  border: '1px solid rgba(255,255,255,0.18)',
                }}
              />
            </div>
          </section>
        ) : (
          <section className="card-navy">
            <div className="row-between">
              <div className="stack-sm">
                <h2 style={{ margin: 0, fontSize: 24 }}>
                  Ready for your next trip?
                </h2>
                <p style={{ margin: 0, color: 'rgba(255,255,255,0.78)' }}>
                  Choose an available vehicle and complete contactless pickup in
                  under 3 minutes.
                </p>
              </div>
              <Link to="/vehicles" className="btn btn-primary">
                Browse Available Fleet <ArrowRight size={16} />
              </Link>
            </div>
          </section>
        )}

        <section className="grid-4">
          <StatCard
            label="Available Fleet"
            value={availableCount}
            hint="Ready for instant pickup"
            icon={CarFront}
          />
          <StatCard
            label="Total Bookings"
            value={bookings.length}
            hint="Reserved, active & completed"
            icon={CalendarCheck}
          />
          <StatCard
            label="Active Trips"
            value={bookings.filter((b) => b.status === 'Active').length}
            hint="Currently checked out"
            icon={KeyRound}
          />
          <StatCard
            label="Completed Receipts"
            value={completedCount}
            hint="Verified digital returns"
            icon={FileText}
          />
        </section>

        <section className="grid-2">
          <div className="card stack-md">
            <div className="row-between">
              <h2
                style={{
                  margin: 0,
                  fontSize: 17,
                  color: 'var(--navy-900)',
                }}
              >
                Recent Bookings &amp; Actions
              </h2>
              <Link to="/bookings" className="btn btn-ghost btn-sm">
                See All <ArrowRight size={14} />
              </Link>
            </div>

            <div className="stack-sm">
              {bookings.slice(0, 3).map((booking) => {
                const vehicle = vehicles.find((v) => v.id === booking.vehicleId)
                return (
                  <div
                    key={booking.id}
                    className="row-between"
                    style={{
                      padding: 12,
                      borderRadius: 10,
                      border: '1px solid var(--slate-200)',
                    }}
                  >
                    <div>
                      <div
                        style={{
                          fontWeight: 700,
                          fontSize: 14,
                          color: 'var(--navy-900)',
                        }}
                      >
                        {vehicle?.name || booking.vehicleId}
                      </div>
                      <div
                        className="tabular"
                        style={{ fontSize: 12, color: 'var(--slate-500)' }}
                      >
                        {booking.id} · {booking.pickupDate} →{' '}
                        {booking.returnDate}
                      </div>
                    </div>

                    <div className="row-gap">
                      <StatusBadge status={booking.status} />
                      {booking.status === 'Reserved' && (
                        <Link
                          to={`/bookings/${booking.id}/pickup-inspection`}
                          className="btn btn-primary btn-sm"
                        >
                          Pickup
                        </Link>
                      )}
                      {booking.status === 'Active' && (
                        <Link
                          to={`/bookings/${booking.id}/return-inspection`}
                          className="btn btn-navy btn-sm"
                        >
                          Return
                        </Link>
                      )}
                      {booking.status === 'Completed' && (
                        <Link
                          to={`/bookings/${booking.id}/receipt`}
                          className="btn btn-secondary btn-sm"
                        >
                          Receipt
                        </Link>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          </div>

          <div className="card stack-md">
            <h2
              style={{
                margin: 0,
                fontSize: 17,
                color: 'var(--navy-900)',
              }}
            >
              Self-Service Inspection Checklist
            </h2>
            <div className="stack-sm" style={{ fontSize: 14 }}>
              <div className="row-gap">
                <CheckCircle2 size={17} color="#2563eb" />
                <span>
                  <strong>1. Reserve Vehicle:</strong> Select car &amp; hub
                  from the live fleet catalog.
                </span>
              </div>
              <div className="row-gap">
                <CheckCircle2 size={17} color="#2563eb" />
                <span>
                  <strong>2. Pickup 4-Side Photos:</strong> Capture Front, Rear,
                  Left &amp; Right angles to lock baseline condition.
                </span>
              </div>
              <div className="row-gap">
                <CheckCircle2 size={17} color="#2563eb" />
                <span>
                  <strong>3. Return &amp; Metrics:</strong> Upload return angles
                  and record final fuel &amp; odometer readings.
                </span>
              </div>
              <div className="row-gap">
                <CheckCircle2 size={17} color="#2563eb" />
                <span>
                  <strong>4. Digital Receipt:</strong> Receive an itemized
                  return receipt immediately.
                </span>
              </div>
            </div>
            <div style={{ marginTop: 'auto' }}>
              <Link to="/vehicles" className="btn btn-secondary">
                Reserve Another Vehicle <ArrowRight size={15} />
              </Link>
            </div>
          </div>
        </section>
      </div>
    </AppLayout>
  )
}
