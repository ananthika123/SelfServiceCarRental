import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Download,
  Eye,
  FileText,
  Sparkles,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { AppLayout } from '../components/AppLayout'
import { StatusBadge } from '../components/StatusBadge'
import { useRental } from '../context/useRental'
import { INSPECTION_SIDES } from '../data/mockData'
import {
  fetchAiReportApi,
  runAiAnalysisApi,
  submitAiDecisionApi,
} from '../services/api'

export function AiComparisonPage() {
  const { bookingId } = useParams()
  const { bookings, vehicles, user, accessToken, appMode, showToast } = useRental()
  const booking = bookings.find(
    (b) => b.id === bookingId || b.bookingCode === bookingId,
  )
  const vehicle = booking
    ? vehicles.find((v) => v.id === booking.vehicleId)
    : null

  const [report, setReport] = useState(null)
  const [notes, setNotes] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const isReviewer = user?.role === 'admin' || user?.role === 'fleet_manager'

  useEffect(() => {
    if (appMode !== 'live' || !accessToken || !booking?.id) return
    fetchAiReportApi(accessToken, booking.id)
      .then(setReport)
      .catch(() => {})
  }, [appMode, accessToken, booking?.id])

  const handleAnalyze = async () => {
    if (!booking) return
    setError('')
    if (appMode !== 'live' || !accessToken) {
      const demoFlagged = Boolean(booking.returnInspection?.damageReported)
      setReport({
        report_id: `AI-DEMO-${booking.id.replace('BK-', '')}`,
        booking_id: booking.id,
        vehicle_id: booking.vehicleId,
        engine: 'Visual Difference Inspection (Demo Simulation)',
        assessment_label:
          'Visual Difference Assessment — Requires Fleet Manager / Admin confirmation before any charge.',
        overall_risk: demoFlagged ? 'elevated' : 'uncertain',
        overall_confidence: demoFlagged ? 0.81 : 0.76,
        requires_manual_review: true,
        human_decision: 'pending',
        summary: demoFlagged
          ? 'Possible exterior change highlighted on Rear View for manual admin verification.'
          : 'Demo side-by-side comparison generated; confirm clean condition or inspect regions.',
        sides: INSPECTION_SIDES.map((s, idx) => ({
          side: s.key,
          opencv_executed: true,
          quality_ok: true,
          suspected_category:
            demoFlagged && idx === 1 ? 'Possible Bumper / Lower Panel Damage' : 'None Detected',
          diff_area_pct: demoFlagged && idx === 1 ? 5.8 : 0.4,
          anomaly_region_count: demoFlagged && idx === 1 ? 1 : 0,
          bounding_boxes:
            demoFlagged && idx === 1 ? [{ x: 145, y: 190, w: 170, h: 75 }] : [],
          confidence: demoFlagged && idx === 1 ? 0.81 : 0.91,
          risk_level: demoFlagged && idx === 1 ? 'elevated' : 'low',
          diagnostic:
            demoFlagged && idx === 1
              ? 'Highlighted lower bumper region shifted compared to pickup baseline.'
              : 'Low visual change detected against pickup baseline.',
        })),
        created_at: new Date().toISOString(),
      })
      return
    }

    setLoading(true)
    try {
      const res = await runAiAnalysisApi(accessToken, booking.id)
      setReport(res)
      showToast('Damage comparison report generated.')
    } catch (err) {
      setError(err.message || 'Could not run visual comparison.')
    } finally {
      setLoading(false)
    }
  }

  const handleDecision = async (decision) => {
    if (!booking) return
    if (appMode !== 'live' || !accessToken) {
      setReport((prev) =>
        prev
          ? {
              ...prev,
              human_decision: decision,
              human_reviewer: user?.name || 'Admin Reviewer',
              human_notes: notes.trim() || `Review recorded: ${decision}`,
              requires_manual_review: decision === 'confirmed_damage',
            }
          : prev,
      )
      showToast(`Review decision saved (${decision}).`)
      return
    }
    setError('')
    try {
      const updated = await submitAiDecisionApi(accessToken, booking.id, {
        decision,
        notes: notes.trim() || `Fleet decision recorded: ${decision}`,
      })
      setReport(updated)
      showToast(`Review decision saved: ${decision}`)
    } catch (err) {
      setError(err.message || 'Failed to record review decision.')
    }
  }

  const handleDownloadReport = () => {
    if (!report) return
    const payload = {
      ...report,
      booking_code: booking?.bookingCode || booking?.id,
      vehicle_name: vehicle?.name,
      vehicle_plate: vehicle?.plate,
    }
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `damage-report-${booking?.bookingCode || booking?.id || 'booking'}.json`
    link.click()
    URL.revokeObjectURL(url)
  }

  return (
    <AppLayout
      title="AI Vehicle Damage Comparison"
      subtitle={
        booking
          ? `${booking.bookingCode || booking.id} · Pickup Baseline vs Return Comparison`
          : 'Vehicle Damage Inspection Report'
      }
    >
      <div className="stack-lg">
        <div className="row-between">
          <Link to="/bookings" className="btn btn-ghost btn-sm">
            <ArrowLeft size={15} /> Back to My Bookings
          </Link>
          <div className="row-gap">
            {booking?.receipt && (
              <Link to={`/bookings/${booking.id}/receipt`} className="btn btn-secondary btn-sm">
                <FileText size={15} /> View Receipt
              </Link>
            )}
            {report && (
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={handleDownloadReport}
              >
                <Download size={15} /> Download Damage Report
              </button>
            )}
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={handleAnalyze}
              disabled={loading || !booking}
            >
              <Sparkles size={15} /> {loading ? 'Analyzing...' : 'Run Damage Comparison'}
            </button>
          </div>
        </div>

        <div
          className="card"
          style={{ background: 'var(--amber-100)', borderColor: '#fcd34d', color: 'var(--amber-700)' }}
        >
          <div className="row-gap" style={{ fontSize: 13 }}>
            <AlertTriangle size={17} />
            <span>
              <strong>Policy Notice:</strong> Automated visual comparison highlights potential
              differences for manual verification. Customers are never charged automatically
              without authorized Fleet Manager or Admin review.
            </span>
          </div>
        </div>

        {error && <div className="alert-error">{error}</div>}

        {report && (report.mismatch_detected || report.overall_risk === 'elevated' || report.sides.some((s) => s.mismatch_detected || !s.quality_ok)) && (
          <div className="alert-error">
            <strong>
              {report.mismatch_detected
                ? 'Photo Mismatch Error:'
                : 'Inspection Alert:'}
            </strong>{' '}
            {report.summary}
          </div>
        )}

        {report && (
          <section className="card stack-md">
            <div className="row-between">
              <div>
                <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>{report.engine}</div>
                <h3 style={{ margin: 0, color: 'var(--navy-900)' }}>
                  Report {report.report_id} · Overall Risk: {report.overall_risk.toUpperCase()}
                </h3>
              </div>
              <div className="row-gap">
                <span className="badge badge-active">
                  Confidence {(report.overall_confidence * 100).toFixed(0)}%
                </span>
                <StatusBadge status={report.human_decision} />
              </div>
            </div>

            <p style={{ margin: 0, color: 'var(--slate-700)', fontSize: 14 }}>{report.summary}</p>

            <div className="grid-2">
              {report.sides.map((s) => {
                const demoFallback = appMode !== 'live' ? vehicle?.image : null
                const pickupPreview =
                  s.pickup_photo_url ||
                  booking?.pickupInspection?.photos?.[s.side]?.preview ||
                  demoFallback
                const returnPreview =
                  s.return_photo_url ||
                  booking?.returnInspection?.photos?.[s.side]?.preview ||
                  demoFallback
                const boxes = Array.isArray(s.bounding_boxes) ? s.bounding_boxes : []

                return (
                  <div
                    key={s.side}
                    className="card stack-sm"
                    style={{
                      background: s.mismatch_detected ? '#fef2f2' : 'var(--slate-50)',
                      borderColor: s.mismatch_detected ? '#fca5a5' : undefined,
                    }}
                  >
                    <div className="row-between">
                      <strong style={{ textTransform: 'capitalize' }}>{s.side} View</strong>
                      <div className="row-gap">
                        {s.mismatch_detected && (
                          <span className="badge badge-flagged">Photo Mismatch</span>
                        )}
                        <span
                          className={`badge ${s.quality_ok === false ? 'badge-flagged' : 'badge-available'}`}
                        >
                          {s.quality_ok === false ? 'Retake Recommended' : 'Quality OK'}
                        </span>
                        <StatusBadge status={s.risk_level} />
                      </div>
                    </div>

                    <div className="grid-2" style={{ gap: 10 }}>
                      <div>
                        <div style={{ fontSize: 11, color: 'var(--slate-500)', marginBottom: 4 }}>
                          Pickup Baseline
                        </div>
                        <div className="photo-preview-box" style={{ aspectRatio: '3 / 2' }}>
                          {pickupPreview ? (
                            <img
                              src={pickupPreview}
                              alt={`Pickup ${s.side}`}
                              style={{ objectFit: 'fill' }}
                            />
                          ) : (
                            <span style={{ fontSize: 11, color: 'var(--slate-500)' }}>No photo</span>
                          )}
                        </div>
                      </div>
                      <div>
                        <div style={{ fontSize: 11, color: 'var(--slate-500)', marginBottom: 4 }}>
                          Return {boxes.length > 0 ? `(${boxes.length} highlighted region${boxes.length > 1 ? 's' : ''})` : ''}
                        </div>
                        <div className="photo-preview-box" style={{ aspectRatio: '3 / 2' }}>
                          {returnPreview ? (
                            <>
                              <img
                                src={returnPreview}
                                alt={`Return ${s.side}`}
                                style={{ objectFit: 'fill' }}
                              />
                              {boxes.length > 0 && (
                                <svg
                                  viewBox="0 0 480 320"
                                  preserveAspectRatio="none"
                                  style={{
                                    position: 'absolute',
                                    inset: 0,
                                    width: '100%',
                                    height: '100%',
                                    pointerEvents: 'none',
                                  }}
                                >
                                  {boxes.map((b, idx) => (
                                    <rect
                                      key={idx}
                                      x={b.x}
                                      y={b.y}
                                      width={b.w}
                                      height={b.h}
                                      fill="rgba(239, 68, 68, 0.16)"
                                      stroke={s.risk_level === 'elevated' ? '#ef4444' : '#f59e0b'}
                                      strokeWidth="4"
                                      rx="4"
                                    />
                                  ))}
                                </svg>
                              )}
                            </>
                          ) : (
                            <span style={{ fontSize: 11, color: 'var(--slate-500)' }}>No photo</span>
                          )}
                        </div>
                      </div>
                    </div>

                    <div style={{ fontSize: 12, color: 'var(--slate-700)' }}>
                      Category: <strong>{s.suspected_category || 'None Detected'}</strong> ·
                      Confidence: <strong>{((s.confidence || 0) * 100).toFixed(0)}%</strong> ·
                      Diff Area: <strong>{s.diff_area_pct}%</strong>
                    </div>
                    <div style={{ fontSize: 12, color: 'var(--slate-600)' }}>{s.diagnostic}</div>
                  </div>
                )
              })}
            </div>

            {isReviewer && (
              <div
                className="card stack-sm"
                style={{ background: 'var(--blue-50)', borderColor: 'var(--blue-100)' }}
              >
                <div className="row-gap" style={{ fontWeight: 700, color: 'var(--navy-900)' }}>
                  <Eye size={16} /> Admin &amp; Fleet Damage Review Decision
                </div>
                <input
                  className="input"
                  placeholder="Review notes (e.g., confirmed bumper scratch vs lighting reflection)"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                />
                <div className="row-gap">
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => handleDecision('approved_clean')}
                  >
                    <CheckCircle2 size={15} /> Approve Clean
                  </button>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => handleDecision('rejected_false_positive')}
                  >
                    False Positive
                  </button>
                  <button
                    type="button"
                    className="btn btn-danger btn-sm"
                    onClick={() => handleDecision('confirmed_damage')}
                  >
                    Confirm Damage
                  </button>
                </div>
              </div>
            )}
          </section>
        )}
      </div>
    </AppLayout>
  )
}
