import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Download,
  Printer,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { AppLayout } from '../components/AppLayout'
import { StatusBadge } from '../components/StatusBadge'
import { useRental } from '../context/useRental'
import { INSPECTION_SIDES } from '../data/mockData'
import { fetchAiReportApi, generateReceiptApi, initiateDepositReleaseApi } from '../services/api'
import { PRICING_CONFIG, formatINR } from '../utils/currency'
import { formatIST } from '../utils/datetime'

export function ReturnReceiptPage() {
  const { bookingId } = useParams()
  const {
    bookings,
    vehicles,
    downloadReceiptFile,
    syncFromBackend,
    accessToken,
    appMode,
    showToast,
  } = useRental()
  const [depositMsg, setDepositMsg] = useState('')
  const [aiReport, setAiReport] = useState(null)
  const [generatingReceipt, setGeneratingReceipt] = useState(false)

  const booking = bookings.find((b) => b.id === bookingId)
  const vehicle = booking
    ? vehicles.find((v) => v.id === booking.vehicleId)
    : null

  useEffect(() => {
    if (appMode !== 'live' || !accessToken || !booking?.id || !booking?.returnInspection) return
    let cancelled = false
    fetchAiReportApi(accessToken, booking.id)
      .then((res) => {
        if (!cancelled) setAiReport(res)
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [appMode, accessToken, booking?.id, booking?.returnInspection])

  if (!booking || !vehicle || !booking.receipt) {
    const canGenerateNow =
      appMode === 'live' &&
      Boolean(accessToken && booking?.id && booking?.returnInspection && !booking?.receipt)
    return (
      <AppLayout title="Digital Return Receipt">
        <div className="card stack-md">
          <h2 style={{ margin: 0, color: 'var(--navy-900)' }}>
            Receipt not generated yet
          </h2>
          <p style={{ margin: 0, color: 'var(--slate-600)' }}>
            {canGenerateNow
              ? 'Your return inspection is saved. Click below to finalize and view your digital receipt.'
              : `Complete the return inspection and fuel/odometer recording to generate a digital receipt for ${bookingId}.`}
          </p>
          <div className="row-gap">
            {canGenerateNow && (
              <button
                type="button"
                className="btn btn-primary"
                disabled={generatingReceipt}
                onClick={async () => {
                  setGeneratingReceipt(true)
                  try {
                    await generateReceiptApi(accessToken, booking.id)
                    await syncFromBackend()
                    showToast('Digital receipt ready.')
                  } catch (err) {
                    showToast(err.message || 'Could not generate receipt.', 'error')
                  } finally {
                    setGeneratingReceipt(false)
                  }
                }}
              >
                {generatingReceipt ? 'Generating Receipt...' : 'Generate Digital Receipt'}
              </button>
            )}
            <Link
              to="/bookings"
              className="btn btn-secondary"
              style={{ width: 'fit-content' }}
            >
              Back to My Bookings
            </Link>
          </div>
        </div>
      </AppLayout>
    )
  }

  const { receipt, pickupInspection, returnInspection } = booking

  return (
    <AppLayout
      title="Digital Return Receipt"
      subtitle={`${receipt.receiptNumber} · Issued for ${booking.bookingCode || booking.id}`}
    >
      <div className="stack-lg">
        <div className="row-between no-print">
          <Link to="/bookings" className="btn btn-ghost btn-sm">
            <ArrowLeft size={15} /> Back to My Bookings
          </Link>

          <div className="row-gap">
            <Link
              to={`/bookings/${booking.id}/ai-comparison`}
              className="btn btn-secondary btn-sm"
            >
              <Sparkles size={15} /> AI Visual Comparison
            </Link>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={async () => {
                if (appMode !== 'live' || !accessToken) {
                  const msg = 'Simulated deposit release initiated in Demo Sandbox.'
                  setDepositMsg(msg)
                  showToast(msg)
                  return
                }
                try {
                  const res = await initiateDepositReleaseApi(accessToken, receipt.id)
                  const msg = `${res.workflow_state} (${res.notice})`
                  setDepositMsg(msg)
                  showToast('Deposit release workflow initiated')
                } catch (err) {
                  setDepositMsg(err.message || 'Could not initiate deposit release.')
                }
              }}
            >
              <ShieldCheck size={15} /> Initiate Deposit Release
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => downloadReceiptFile(booking, 'json')}
            >
              <Download size={15} /> Download JSON
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => downloadReceiptFile(booking, 'txt')}
            >
              <Download size={15} /> Download TXT
            </button>
            <button
              type="button"
              className="btn btn-navy btn-sm"
              onClick={() => window.print()}
            >
              <Printer size={15} /> Print Receipt
            </button>
          </div>
        </div>

        {depositMsg && (
          <div
            className="card"
            style={{ background: 'var(--blue-50)', borderColor: 'var(--blue-100)', fontSize: 13 }}
          >
            {depositMsg}
          </div>
        )}

        {aiReport && (aiReport.mismatch_detected || aiReport.overall_risk === 'elevated' || aiReport.requires_manual_review) && (
          <div className="alert-error row-between" style={{ gap: 12 }}>
            <div className="row-gap">
              <AlertTriangle size={18} />
              <span>
                <strong>
                  {aiReport.mismatch_detected
                    ? 'Photo Mismatch Detected:'
                    : 'Visual Comparison Alert:'}
                </strong>{' '}
                {aiReport.summary}
              </span>
            </div>
            <Link
              to={`/bookings/${booking.id}/ai-comparison`}
              className="btn btn-secondary btn-sm"
            >
              Inspect Comparison
            </Link>
          </div>
        )}

        <section className="card stack-lg">
          <div
            className="row-between"
            style={{
              paddingBottom: 18,
              borderBottom: '1px solid var(--slate-200)',
            }}
          >
            <div>
              <div className="row-gap" style={{ marginBottom: 6, flexWrap: 'wrap' }}>
                <StatusBadge status={receipt.paymentStatus} />
                <span className="badge" style={{ background: 'var(--slate-100)', color: 'var(--slate-700)' }}>
                  {receipt.paymentMethod || booking.paymentMethod || 'Pay at Pickup'}
                </span>
                <StatusBadge status={receipt.reviewStatus} />
                <span className="badge badge-active">
                  Refundable Deposit ({formatINR(receipt.securityDepositAmount ?? PRICING_CONFIG.defaultDeposit)}):{' '}
                  {receipt.securityDepositStatus || 'Pending Release'}
                </span>
              </div>
              <h2
                className="tabular"
                style={{ margin: 0, fontSize: 24, color: 'var(--navy-900)' }}
              >
                {receipt.receiptNumber}
              </h2>
              <div style={{ fontSize: 13, color: 'var(--slate-500)' }}>
                Booking {receipt.bookingCode || booking.bookingCode || booking.id} · Issued{' '}
                {formatIST(receipt.issuedAt)}
                {(receipt.transactionReference || booking.transactionReference) && (
                  <> · Ref {receipt.transactionReference || booking.transactionReference}</>
                )}
              </div>
            </div>

            <div style={{ textAlign: 'right' }}>
              <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                Total Settled
              </div>
              <div
                className="tabular"
                style={{ fontSize: 30, fontWeight: 700, color: 'var(--navy-900)' }}
              >
                {formatINR(receipt.totalAmount, { decimals: 2 })}
              </div>
            </div>
          </div>

          <div className="grid-4">
            <div>
              <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                Customer
              </div>
              <div style={{ fontWeight: 700, color: 'var(--navy-900)' }}>
                {receipt.customerName || booking.customerName}
              </div>
              <div style={{ fontSize: 13, color: 'var(--slate-600)' }}>
                {receipt.customerEmail || booking.customerEmail}
              </div>
            </div>
            <div>
              <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                Vehicle &amp; Plate
              </div>
              <div style={{ fontWeight: 700, color: 'var(--navy-900)' }}>
                {receipt.vehicleName || vehicle.name}
              </div>
              <div style={{ fontSize: 13, color: 'var(--slate-600)' }}>
                Plate {receipt.vehiclePlate || vehicle.plate}
              </div>
            </div>
            <div>
              <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                Pickup Baseline
              </div>
              <div className="tabular" style={{ fontWeight: 700 }}>
                {pickupInspection?.odometerKm?.toLocaleString()} km ·{' '}
                {pickupInspection?.fuelLevel}%
              </div>
              <div style={{ fontSize: 13, color: 'var(--slate-600)' }}>
                {booking.pickupDate} · {booking.pickupLocation || booking.pickupHub}
              </div>
            </div>
            <div>
              <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                Return Verified
              </div>
              <div className="tabular" style={{ fontWeight: 700 }}>
                {returnInspection?.odometerKm?.toLocaleString()} km ·{' '}
                {returnInspection?.fuelLevel}%
              </div>
              <div style={{ fontSize: 13, color: 'var(--slate-600)' }}>
                {booking.returnDate} · {booking.returnLocation || booking.pickupHub} (Driven{' '}
                {receipt.distanceDrivenKm.toLocaleString()} km)
              </div>
            </div>
          </div>

          <div
            style={{
              padding: 18,
              borderRadius: 12,
              background: 'var(--slate-50)',
              border: '1px solid var(--slate-200)',
            }}
            className="stack-sm"
          >
            <div className="row-between" style={{ fontSize: 14 }}>
              <span>Daily Rental Rate</span>
              <strong className="tabular">{formatINR(receipt.dailyRate || booking.dailyRate)}/day</strong>
            </div>
            <div className="row-between" style={{ fontSize: 14 }}>
              <span>Number of Rental Days</span>
              <strong className="tabular">{receipt.rentalDays || booking.days}</strong>
            </div>
            <div className="row-between" style={{ fontSize: 14 }}>
              <span>
                Base Rental Amount ({receipt.rentalDays || booking.days} days ×{' '}
                {formatINR(receipt.dailyRate || booking.dailyRate)})
              </span>
              <strong className="tabular">
                {formatINR(receipt.baseRentalFee, { decimals: 2 })}
              </strong>
            </div>
            <div className="row-between" style={{ fontSize: 14 }}>
              <span>GST (18%)</span>
              <strong className="tabular">
                {formatINR(receipt.taxAmount ?? booking.taxAmount ?? 0, { decimals: 2 })}
              </strong>
            </div>
            <div className="row-between" style={{ fontSize: 14 }}>
              <span>
                Extra Mileage Fee (Included {receipt.includedKm} km)
              </span>
              <strong className="tabular">
                {formatINR(receipt.extraMileageFee, { decimals: 2 })}
              </strong>
            </div>
            <div className="row-between" style={{ fontSize: 14 }}>
              <span>
                Refueling Adjustment (Fuel drop: {receipt.fuelDifferencePct}%)
              </span>
              <strong className="tabular">
                {formatINR(receipt.refuelFee, { decimals: 2 })}
              </strong>
            </div>
            <div className="row-between" style={{ fontSize: 14 }}>
              <span>Authorized Damage Charge</span>
              <strong className="tabular">
                {formatINR(receipt.damageAssessmentFee, { decimals: 2 })}
              </strong>
            </div>
            <div className="row-between" style={{ fontSize: 14 }}>
              <span>Self-Service Inspection &amp; Digital Key Fee</span>
              <strong className="tabular">
                {formatINR(receipt.serviceFee, { decimals: 2 })}
              </strong>
            </div>
            <div
              className="row-between"
              style={{
                borderTop: '1px solid var(--slate-300)',
                paddingTop: 10,
                fontSize: 17,
              }}
            >
              <strong>Final Payable Total</strong>
              <strong className="tabular" style={{ color: 'var(--navy-900)' }}>
                {formatINR(receipt.totalAmount, { decimals: 2 })}
              </strong>
            </div>
            <div className="row-between" style={{ fontSize: 13, color: 'var(--slate-600)' }}>
              <span>Payment Method &amp; Status</span>
              <span>
                <strong>{receipt.paymentMethod || booking.paymentMethod || 'Pay at Pickup'}</strong> ·{' '}
                <strong>{receipt.paymentStatus}</strong>
              </span>
            </div>
            <div className="row-between" style={{ fontSize: 13, color: 'var(--slate-600)' }}>
              <span>Refundable Security Deposit (Held / Released Separately)</span>
              <span className="tabular">
                <strong>
                  {formatINR(receipt.securityDepositAmount ?? PRICING_CONFIG.defaultDeposit)}
                </strong>{' '}
                ({receipt.securityDepositStatus || 'Pending Release'})
              </span>
            </div>
          </div>

          <div className="stack-sm">
            <div className="row-gap">
              <ShieldCheck size={17} color="#047857" />
              <strong style={{ fontSize: 14, color: 'var(--navy-900)' }}>
                Pickup vs. Return Four-Side Comparison
              </strong>
            </div>

            <div className="grid-4">
              {INSPECTION_SIDES.map((side) => {
                const retPhoto = returnInspection?.photos?.[side.key]
                const pickPhoto = pickupInspection?.photos?.[side.key]
                const aiSide = aiReport?.sides?.find((s) => s.side === side.key)
                const isSideFlagged = Boolean(
                  aiSide?.mismatch_detected || aiSide?.risk_level === 'elevated' || aiSide?.quality_ok === false,
                )
                return (
                  <div
                    key={side.key}
                    style={{
                      border: `1px solid ${isSideFlagged ? '#fca5a5' : 'var(--slate-200)'}`,
                      borderRadius: 10,
                      overflow: 'hidden',
                    }}
                  >
                    <div
                      style={{
                        display: 'grid',
                        gridTemplateColumns: '1fr 1fr',
                        gap: 2,
                        background: 'var(--slate-200)',
                      }}
                    >
                      <img
                        src={aiSide?.pickup_photo_url || pickPhoto?.preview || vehicle.image}
                        alt={`Pickup ${side.label}`}
                        style={{
                          width: '100%',
                          aspectRatio: '4 / 3',
                          objectFit: 'cover',
                          display: 'block',
                        }}
                      />
                      <img
                        src={aiSide?.return_photo_url || retPhoto?.preview || vehicle.image}
                        alt={`Return ${side.label}`}
                        style={{
                          width: '100%',
                          aspectRatio: '4 / 3',
                          objectFit: 'cover',
                          display: 'block',
                        }}
                      />
                    </div>
                    <div
                      className="row-between"
                      style={{ padding: '7px 10px', fontSize: 11, fontWeight: 600 }}
                    >
                      <span>{side.label} (Pickup | Return)</span>
                      {isSideFlagged ? (
                        <span className="row-gap" style={{ gap: 4, color: '#b91c1c' }}>
                          <AlertTriangle size={14} color="#b91c1c" />
                          {aiSide?.mismatch_detected ? 'Mismatch' : 'Flagged'}
                        </span>
                      ) : (
                        <CheckCircle2 size={14} color="#047857" />
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        </section>
      </div>
    </AppLayout>
  )
}
