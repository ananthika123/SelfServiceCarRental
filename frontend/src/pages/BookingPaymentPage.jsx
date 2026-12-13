import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  CreditCard,
  FileText,
  Info,
  KeyRound,
  QrCode,
  ShieldCheck,
  Wallet,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { AppLayout } from '../components/AppLayout'
import { StatusBadge } from '../components/StatusBadge'
import { useRental } from '../context/useRental'
import { fetchBookingPaymentApi } from '../services/api'
import { PRICING_CONFIG, computeBookingQuoteINR, formatINR } from '../utils/currency'
import { formatIST } from '../utils/datetime'

export function BookingPaymentPage() {
  const { bookingId } = useParams()
  const {
    appMode,
    accessToken,
    bookings,
    vehicles,
    payments,
    processBookingPayment,
  } = useRental()

  const booking = bookings.find(
    (b) => b.id === bookingId || b.bookingCode === bookingId,
  )
  const vehicle = booking
    ? vehicles.find((v) => v.id === booking.vehicleId)
    : null

  const contextPayment =
    payments.find((p) => p.booking_id === booking?.id) ||
    booking?.payment ||
    null

  const [livePayment, setLivePayment] = useState(null)
  const [selectedMethod, setSelectedMethod] = useState(
    contextPayment?.payment_method || booking?.paymentMethod || 'Demo UPI',
  )
  const [upiId, setUpiId] = useState(contextPayment?.upi_id || 'driver@okicici')
  const [submitting, setSubmitting] = useState(false)
  const [feedback, setFeedback] = useState(null)

  useEffect(() => {
    if (appMode !== 'live' || !accessToken || !booking?.id) return
    let cancelled = false
    fetchBookingPaymentApi(accessToken, booking.id)
      .then((res) => {
        if (!cancelled) {
          setLivePayment(res)
          if (res?.payment_method) setSelectedMethod(res.payment_method)
          if (res?.upi_id) setUpiId(res.upi_id)
        }
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [appMode, accessToken, booking?.id])

  if (!booking) {
    return (
      <AppLayout title="Booking Payment">
        <div className="card stack-md">
          <h2 style={{ margin: 0, color: 'var(--navy-900)' }}>Booking not found</h2>
          <Link to="/bookings" className="btn btn-primary" style={{ width: 'fit-content' }}>
            Back to My Bookings
          </Link>
        </div>
      </AppLayout>
    )
  }

  const payment = livePayment || contextPayment
  const currentStatus =
    payment?.payment_status || booking.paymentStatus || 'Pending'
  const currentMethod =
    payment?.payment_method || booking.paymentMethod || 'Pay at Pickup'
  const txReference =
    payment?.transaction_reference || booking.transactionReference || 'Pending generation'

  const quote = computeBookingQuoteINR({
    dailyRate: booking.dailyRate,
    days: booking.days,
    category: vehicle?.category,
    explicitDeposit: booking.securityDepositAmount,
  })
  const baseRental = booking.subtotalAmount ?? quote.subtotalAmount
  const gstAmount = booking.taxAmount ?? quote.taxAmount
  const payableAmount =
    payment?.amount ?? booking.receipt?.totalAmount ?? booking.estimatedTotal ?? quote.totalAmount
  const securityDeposit =
    payment?.security_deposit_amount ??
    booking.securityDepositAmount ??
    PRICING_CONFIG.defaultDeposit

  const isFinalized =
    currentStatus === 'Successful' || currentStatus === 'Refunded'
  const isPayAtPickupAlreadyPending =
    currentMethod === 'Pay at Pickup' && currentStatus === 'Pending'

  const handleSubmit = async (outcome = 'success') => {
    setSubmitting(true)
    setFeedback(null)
    try {
      const saved = await processBookingPayment({
        bookingId: booking.id,
        paymentMethod: selectedMethod,
        upiId: selectedMethod === 'Demo UPI' ? upiId : '',
        simulateOutcome: outcome,
      })
      if (saved) setLivePayment(saved)
      setFeedback({
        type: saved?.payment_status === 'Failed' ? 'error' : 'success',
        text:
          saved?.payment_status === 'Successful'
            ? 'Demo UPI payment succeeded (Simulated — No Real Money Transferred). Digital car unlock still follows pickup verification and window rules.'
            : saved?.payment_status === 'Failed'
              ? 'Demo UPI payment was simulated as Failed. No money was transferred; you may retry or choose Pay at Pickup.'
              : 'Pay at Pickup confirmed. Your rental payment remains Pending until settled at handover.',
      })
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err.message || 'Unable to process payment action right now.',
      })
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AppLayout
      title={`Payment · ${booking.bookingCode || booking.id}`}
      subtitle={`${vehicle?.name || booking.vehicleId} · Hackathon Demo Payment & Price Breakdown`}
    >
      <div className="stack-lg">
        <div className="row-between" style={{ gap: 12, flexWrap: 'wrap' }}>
          <Link to={`/bookings/${booking.id}`} className="btn btn-ghost btn-sm">
            <ArrowLeft size={15} /> Back to Booking Details
          </Link>
          <div className="row-gap" style={{ flexWrap: 'wrap' }}>
            <StatusBadge status={currentStatus} />
            <span className="badge badge-active">{currentMethod}</span>
          </div>
        </div>

        <div className="grid-2" style={{ alignItems: 'start', gap: 20 }}>
          {/* Left column: Price Breakdown & Payment History */}
          <div className="stack-lg">
            <section className="card stack-md">
              <div className="row-between">
                <h2 style={{ margin: 0, fontSize: 18, color: 'var(--navy-900)' }}>
                  INR Price Summary
                </h2>
                <span className="tabular" style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                  {booking.days} {booking.days === 1 ? 'day' : 'days'} @ {formatINR(booking.dailyRate)}/day
                </span>
              </div>

              <div
                className="stack-sm"
                style={{
                  padding: 16,
                  borderRadius: 12,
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
                  <strong className="tabular">{formatINR(baseRental, { decimals: 2 })}</strong>
                </div>
                <div className="row-between" style={{ fontSize: 14 }}>
                  <span>GST (18%)</span>
                  <strong className="tabular">{formatINR(gstAmount, { decimals: 2 })}</strong>
                </div>
                <div
                  className="row-between"
                  style={{
                    borderTop: '1px solid var(--slate-300)',
                    paddingTop: 10,
                    fontSize: 17,
                  }}
                >
                  <strong>Final Payable Rental Amount</strong>
                  <strong className="tabular" style={{ color: 'var(--navy-900)' }}>
                    {formatINR(payableAmount, { decimals: 2 })}
                  </strong>
                </div>
              </div>

              <div
                style={{
                  padding: 12,
                  borderRadius: 10,
                  background: '#eef6ff',
                  border: '1px solid #bfdbfe',
                }}
                className="row-between"
              >
                <div className="row-gap" style={{ gap: 8 }}>
                  <ShieldCheck size={16} color="var(--blue-600)" />
                  <div>
                    <div style={{ fontSize: 13, fontWeight: 700, color: 'var(--navy-900)' }}>
                      Refundable Security Deposit (Separate)
                    </div>
                    <div style={{ fontSize: 12, color: 'var(--slate-600)' }}>
                      Held independently from rental charges and refunded post-return inspection.
                    </div>
                  </div>
                </div>
                <strong className="tabular" style={{ color: 'var(--navy-900)' }}>
                  {formatINR(securityDeposit)}
                </strong>
              </div>
            </section>

            <section className="card stack-sm">
              <div className="row-between">
                <h3 style={{ margin: 0, fontSize: 16, color: 'var(--navy-900)' }}>
                  Payment Record
                </h3>
                <StatusBadge status={currentStatus} />
              </div>
              <div style={{ fontSize: 13, color: 'var(--slate-600)' }} className="stack-sm">
                <div className="row-between">
                  <span>Selected Method</span>
                  <strong>{currentMethod}</strong>
                </div>
                <div className="row-between">
                  <span>Transaction Reference</span>
                  <strong className="tabular">{txReference}</strong>
                </div>
                {payment?.upi_id && (
                  <div className="row-between">
                    <span>Demo UPI ID</span>
                    <strong>{payment.upi_id}</strong>
                  </div>
                )}
                {payment?.paid_at && (
                  <div className="row-between">
                    <span>Recorded At (IST)</span>
                    <strong className="tabular">{formatIST(payment.paid_at)}</strong>
                  </div>
                )}
              </div>
              <div style={{ fontSize: 12, color: 'var(--slate-500)', paddingTop: 4 }}>
                <Info size={13} style={{ verticalAlign: '-2px', marginRight: 4 }} />
                Note: Completing payment does not unlock the vehicle automatically. Smart-lock
                access requires valid pickup timing and verification rules.
              </div>
            </section>
          </div>

          {/* Right column: Method Selection & Demo Payment Controls */}
          <section className="card stack-md">
            <div>
              <h2 style={{ margin: 0, fontSize: 18, color: 'var(--navy-900)' }}>
                Select Payment Option
              </h2>
              <span style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                Choose Pay at Pickup or test Demo UPI (simulated for hackathon demonstration).
              </span>
            </div>

            {feedback && (
              <div className={feedback.type === 'error' ? 'alert-error' : 'alert-success'}>
                {feedback.type === 'error' ? <AlertTriangle size={16} /> : <CheckCircle2 size={16} />}
                <span>{feedback.text}</span>
              </div>
            )}

            {isFinalized ? (
              <div className="stack-md">
                <div className="alert-success">
                  <CheckCircle2 size={16} />
                  <span>
                    Payment status is already <strong>{currentStatus}</strong> (Ref:{' '}
                    <span className="tabular">{txReference}</span>). Duplicate payment attempts are
                    blocked.
                  </span>
                </div>
                <div className="row-gap" style={{ flexWrap: 'wrap' }}>
                  <Link to={`/bookings/${booking.id}`} className="btn btn-primary">
                    <KeyRound size={15} /> Go to Booking &amp; Digital Key
                  </Link>
                  {booking.receipt && (
                    <Link to={`/bookings/${booking.id}/receipt`} className="btn btn-secondary">
                      <FileText size={15} /> View Digital Receipt
                    </Link>
                  )}
                </div>
              </div>
            ) : (
              <>
                <div className="stack-sm">
                  <button
                    type="button"
                    onClick={() => setSelectedMethod('Pay at Pickup')}
                    style={{
                      textAlign: 'left',
                      padding: 14,
                      borderRadius: 12,
                      border:
                        selectedMethod === 'Pay at Pickup'
                          ? '2px solid var(--blue-600)'
                          : '1px solid var(--slate-200)',
                      background:
                        selectedMethod === 'Pay at Pickup' ? '#eff6ff' : '#ffffff',
                      cursor: 'pointer',
                    }}
                  >
                    <div className="row-between">
                      <div className="row-gap">
                        <Wallet size={18} color="var(--blue-600)" />
                        <strong style={{ color: 'var(--navy-900)' }}>
                          Option A — Pay at Pickup
                        </strong>
                      </div>
                      <span className="badge badge-maintenance">Pending until Desk Settlement</span>
                    </div>
                    <p style={{ margin: '6px 0 0', fontSize: 13, color: 'var(--slate-600)' }}>
                      Pay{' '}
                      <strong className="tabular">
                        {formatINR(payableAmount, { decimals: 2 })}
                      </strong>{' '}
                      at vehicle handover. Admin marks payment as paid upon collection.
                    </p>
                  </button>

                  <button
                    type="button"
                    onClick={() => setSelectedMethod('Demo UPI')}
                    style={{
                      textAlign: 'left',
                      padding: 14,
                      borderRadius: 12,
                      border:
                        selectedMethod === 'Demo UPI'
                          ? '2px solid var(--blue-600)'
                          : '1px solid var(--slate-200)',
                      background: selectedMethod === 'Demo UPI' ? '#eff6ff' : '#ffffff',
                      cursor: 'pointer',
                    }}
                  >
                    <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                      <div className="row-gap">
                        <QrCode size={18} color="var(--blue-600)" />
                        <strong style={{ color: 'var(--navy-900)' }}>
                          Option B — Demo UPI Payment
                        </strong>
                      </div>
                      <span className="badge badge-active">
                        Demo Payment – No Real Money Transferred
                      </span>
                    </div>
                    <p style={{ margin: '6px 0 0', fontSize: 13, color: 'var(--slate-600)' }}>
                      Simulate instant UPI success or failure and generate a demo transaction
                      reference in the database.
                    </p>
                  </button>
                </div>

                {selectedMethod === 'Pay at Pickup' ? (
                  <div className="stack-md">
                    {isPayAtPickupAlreadyPending ? (
                      <div className="alert-info">
                        <Info size={16} />
                        <span>
                          Pay at Pickup is already registered as <strong>Pending</strong> for{' '}
                          <strong className="tabular">
                            {formatINR(payableAmount, { decimals: 2 })}
                          </strong>
                          . Switch to Demo UPI above if you prefer instant simulation, or present
                          this booking at pickup.
                        </span>
                      </div>
                    ) : (
                      <button
                        type="button"
                        className="btn btn-primary"
                        disabled={submitting}
                        onClick={() => handleSubmit('success')}
                      >
                        <Wallet size={16} />
                        {submitting
                          ? 'Confirming...'
                          : `Confirm Pay at Pickup (${formatINR(payableAmount, { decimals: 2 })})`}
                      </button>
                    )}
                  </div>
                ) : (
                  <div className="stack-md">
                    <div
                      style={{
                        padding: 12,
                        borderRadius: 10,
                        background: '#fffbeb',
                        border: '1px solid #fde68a',
                        fontSize: 12,
                        color: '#92400e',
                        fontWeight: 600,
                      }}
                    >
                      Demo Payment – No Real Money Transferred. All amounts and status updates are
                      verified on the FastAPI backend.
                    </div>

                    <div className="field">
                      <label htmlFor="demo-upi-id">Demo UPI ID</label>
                      <input
                        id="demo-upi-id"
                        className="input"
                        value={upiId}
                        onChange={(e) => setUpiId(e.target.value)}
                        placeholder="driver@okicici"
                      />
                    </div>

                    <div className="row-gap" style={{ flexWrap: 'wrap' }}>
                      <button
                        type="button"
                        className="btn btn-primary"
                        disabled={submitting}
                        onClick={() => handleSubmit('success')}
                      >
                        <CreditCard size={16} />
                        {submitting
                          ? 'Processing...'
                          : `Simulate UPI Success (${formatINR(payableAmount, { decimals: 2 })})`}
                      </button>
                      <button
                        type="button"
                        className="btn btn-danger-outline"
                        disabled={submitting}
                        onClick={() => handleSubmit('failed')}
                      >
                        <AlertTriangle size={16} /> Simulate UPI Failure
                      </button>
                    </div>
                  </div>
                )}
              </>
            )}
          </section>
        </div>
      </div>
    </AppLayout>
  )
}
