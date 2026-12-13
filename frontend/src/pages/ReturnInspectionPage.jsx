import { ArrowLeft, ArrowRight, ClipboardCheck } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AppLayout } from '../components/AppLayout'
import { FourSidePhotoUploader } from '../components/FourSidePhotoUploader'
import { INSPECTION_SIDES } from '../data/mockData'
import { useRental } from '../context/useRental'
import {
  deleteInspectionPhotoApi,
  fetchInspectionPhotosApi,
  uploadInspectionPhotoApi,
  verifyReturnPhotoSideApi,
} from '../services/api'

function mapRemoteRefToPhotoState(ref) {
  if (!ref) return null
  return {
    name: ref.filename || `${ref.side}.jpg`,
    preview: ref.signed_url || ref.path,
    uploadedAt: ref.uploaded_at,
    uploadStatus: 'uploaded',
    ref,
  }
}

export function ReturnInspectionPage() {
  const { bookingId } = useParams()
  const {
    appMode,
    accessToken,
    bookings,
    vehicles,
    returnDrafts,
    saveReturnDraft,
    showToast,
  } = useRental()
  const navigate = useNavigate()

  const booking = bookings.find((b) => b.id === bookingId || b.bookingCode === bookingId)
  const vehicle = booking
    ? vehicles.find((v) => v.id === booking.vehicleId)
    : null
  const existingDraft = booking ? returnDrafts[booking.id] : returnDrafts[bookingId]

  const [frontPhoto, setFrontPhoto] = useState(
    () => existingDraft?.photos?.front || null,
  )
  const [rearPhoto, setRearPhoto] = useState(
    () => existingDraft?.photos?.rear || null,
  )
  const [leftPhoto, setLeftPhoto] = useState(
    () => existingDraft?.photos?.left || null,
  )
  const [rightPhoto, setRightPhoto] = useState(
    () => existingDraft?.photos?.right || null,
  )

  const [damageReported, setDamageReported] = useState(
    () => Boolean(existingDraft?.damageReported),
  )
  const [damageSeverity, setDamageSeverity] = useState(
    () => existingDraft?.damageSeverity || 'Minor',
  )
  const [notes, setNotes] = useState(() => existingDraft?.notes || '')
  const [mismatchAck, setMismatchAck] = useState(false)
  const [error, setError] = useState('')
  const [hydratedKey, setHydratedKey] = useState('')
  const loadingSaved =
    appMode === 'live' &&
    Boolean(accessToken && booking?.id) &&
    hydratedKey !== `${booking?.id}:return`

  const setSideState = useCallback((sideKey, nextVal) => {
    if (sideKey === 'front') setFrontPhoto(nextVal)
    else if (sideKey === 'rear') setRearPhoto(nextVal)
    else if (sideKey === 'left') setLeftPhoto(nextVal)
    else if (sideKey === 'right') setRightPhoto(nextVal)
  }, [])

  const [freshBaselinePhotos, setFreshBaselinePhotos] = useState(null)

  useEffect(() => {
    if (appMode !== 'live' || !accessToken || !booking?.id) return
    let cancelled = false
    const key = `${booking.id}:return`
    fetchInspectionPhotosApi(accessToken, booking.id, 'return')
      .then((res) => {
        if (cancelled) return
        const remote = res?.photos || {}
        if (remote.front) setFrontPhoto(mapRemoteRefToPhotoState(remote.front))
        if (remote.rear) setRearPhoto(mapRemoteRefToPhotoState(remote.rear))
        if (remote.left) setLeftPhoto(mapRemoteRefToPhotoState(remote.left))
        if (remote.right) setRightPhoto(mapRemoteRefToPhotoState(remote.right))
      })
      .catch((err) => {
        if (!cancelled) {
          console.warn('Could not restore return inspection photos:', err)
          setError('Could not restore previously saved photos. Please refresh or re-upload if missing.')
        }
      })
      .finally(() => {
        if (!cancelled) setHydratedKey(key)
      })
    fetchInspectionPhotosApi(accessToken, booking.id, 'pickup')
      .then((res) => {
        if (cancelled) return
        const remote = res?.photos || {}
        const mapped = {}
        for (const k of ['front', 'rear', 'left', 'right']) {
          if (remote[k]) mapped[k] = mapRemoteRefToPhotoState(remote[k])
        }
        if (Object.keys(mapped).length > 0) setFreshBaselinePhotos(mapped)
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [appMode, accessToken, booking?.id])

  const sidePhotos = {
    front: frontPhoto,
    rear: rearPhoto,
    left: leftPhoto,
    right: rightPhoto,
  }
  const sidePhotosRef = useRef(sidePhotos)
  useEffect(() => {
    sidePhotosRef.current = {
      front: frontPhoto,
      rear: rearPhoto,
      left: leftPhoto,
      right: rightPhoto,
    }
  }, [frontPhoto, rearPhoto, leftPhoto, rightPhoto])

  const uploadedCount = INSPECTION_SIDES.filter(
    (s) => sidePhotos[s.key]?.uploadStatus === 'uploaded',
  ).length

  const performUpload = useCallback(
    async (sideKey, payload) => {
      if (!booking) return
      if (payload.error) {
        setSideState(sideKey, (prev) => ({
          ...(prev || {}),
          error: payload.error,
          uploadStatus: prev?.uploadStatus === 'uploaded' ? 'uploaded' : 'error',
        }))
        return
      }

      const { file, name, sizeKb, preview } = payload
      setError('')

      if (appMode !== 'live' || !accessToken) {
        setSideState(sideKey, {
          file,
          name,
          sizeKb,
          preview,
          uploadedAt: new Date().toISOString(),
          uploadStatus: 'uploaded',
        })
        showToast(`Demo return ${sideKey} photo ready`)
        return
      }

      setSideState(sideKey, {
        file,
        name,
        sizeKb,
        preview,
        uploadStatus: 'uploading',
      })

      try {
        const ref = await uploadInspectionPhotoApi(accessToken, booking.id, {
          stage: 'return',
          side: sideKey,
          file,
        })
        let mismatchMsg = ''
        let mismatchDetected = false
        try {
          const sideCheck = await verifyReturnPhotoSideApi(accessToken, booking.id, {
            side: sideKey,
            file,
          })
          if (sideCheck?.mismatch_detected) {
            mismatchDetected = true
            mismatchMsg =
              sideCheck.diagnostic ||
              `Photo mismatch: Uploaded return ${sideKey} photo does not match the pickup vehicle photo.`
          } else if (sideCheck?.quality_ok === false && sideCheck?.quality_issue) {
            mismatchMsg = sideCheck.quality_issue
          }
        } catch {
          // Non-blocking fallback if live side verification is unavailable
        }
        setSideState(sideKey, {
          file,
          name: ref.filename || name,
          sizeKb,
          preview,
          uploadedAt: ref.uploaded_at || new Date().toISOString(),
          uploadStatus: 'uploaded',
          ref,
          mismatchDetected,
          error: mismatchMsg || undefined,
        })
        if (mismatchDetected) {
          setMismatchAck(false)
          setError(mismatchMsg)
        }
      } catch (err) {
        console.warn('Return photo upload error:', err)
        setSideState(sideKey, {
          file,
          name,
          sizeKb,
          preview,
          uploadStatus: 'error',
          error: 'Your photo could not be uploaded. Please try again.',
        })
      }
    },
    [appMode, accessToken, booking, setSideState, showToast],
  )

  const handleRetrySide = useCallback(
    (sideKey) => {
      const current = sidePhotosRef.current?.[sideKey]
      if (current?.file) {
        performUpload(sideKey, {
          file: current.file,
          name: current.name,
          sizeKb: current.sizeKb,
          preview: current.preview,
        })
      }
    },
    [performUpload],
  )

  const handleRemoveSide = useCallback(
    async (sideKey) => {
      setSideState(sideKey, null)
      setError('')
      if (appMode === 'live' && accessToken && booking?.id) {
        await deleteInspectionPhotoApi(accessToken, booking.id, {
          stage: 'return',
          side: sideKey,
        }).catch(() => {})
      }
    },
    [appMode, accessToken, booking, setSideState],
  )

  const handleDemoFill = useCallback(() => {
    if (!vehicle?.image) return
    for (const side of INSPECTION_SIDES) {
      setSideState(side.key, {
        name: `demo-return-${side.key}.jpg`,
        sizeKb: 142,
        preview: vehicle.image,
        uploadedAt: new Date().toISOString(),
        uploadStatus: 'uploaded',
      })
    }
  }, [setSideState, vehicle])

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

  if (booking.status !== 'Active') {
    return (
      <AppLayout title="Return Inspection" subtitle={`${booking.bookingCode || booking.id} · ${vehicle.name}`}>
        <div className="card stack-md">
          <h2 style={{ margin: 0, color: 'var(--navy-900)' }}>
            {booking.status === 'Completed'
              ? 'Your return inspection has already been submitted.'
              : booking.status === 'Reserved'
                ? 'Complete pickup inspection first'
                : 'Return inspection unavailable'}
          </h2>
          <p style={{ margin: 0, color: 'var(--slate-600)' }}>
            {booking.status === 'Completed'
              ? 'This rental is already returned and ready in your digital receipt.'
              : booking.status === 'Reserved'
                ? 'Please complete pickup inspection and collect your vehicle before starting a return inspection.'
                : 'This booking was cancelled and cannot undergo return inspection.'}
          </p>
          <div className="row-gap">
            {booking.status === 'Completed' && (
              <Link to={`/bookings/${booking.id}/receipt`} className="btn btn-primary">
                View Digital Receipt
              </Link>
            )}
            {booking.status === 'Reserved' && (
              <Link to={`/bookings/${booking.id}/pickup-inspection`} className="btn btn-primary">
                Start Pickup Inspection
              </Link>
            )}
            <Link to={`/bookings/${booking.id}`} className="btn btn-secondary">
              Booking Details
            </Link>
          </div>
        </div>
      </AppLayout>
    )
  }

  const mismatchedSides = INSPECTION_SIDES.filter(
    (s) => Boolean(sidePhotos[s.key]?.mismatchDetected),
  )

  const handleNext = (e) => {
    e.preventDefault()
    const missing = INSPECTION_SIDES.filter(
      (side) => sidePhotos[side.key]?.uploadStatus !== 'uploaded',
    )
    if (missing.length > 0) {
      setError(
        `All 4 return photos must be uploaded before continuing (remaining: ${missing.map((m) => m.label).join(', ')}).`,
      )
      return
    }
    if (mismatchedSides.length > 0 && !mismatchAck) {
      setError(
        `Photo mismatch detected on ${mismatchedSides.map((m) => m.label).join(', ')}. Please replace with the matching vehicle photo or confirm manual Admin review below.`,
      )
      return
    }
    if (damageReported && notes.trim().length < 5) {
      setError('Please describe the new damage before continuing.')
      return
    }

    setError('')
    saveReturnDraft(booking.id, {
      photos: sidePhotos,
      damageReported,
      damageSeverity: damageReported ? damageSeverity : 'None',
      notes: notes.trim(),
    })
    navigate(`/bookings/${booking.id}/return-metrics`)
  }

  return (
    <AppLayout
      title="Return Inspection"
      subtitle={`${booking.bookingCode || booking.id} · Compare with pickup baseline & upload return photos`}
    >
      <div className="stack-lg">
        <div className="row-between">
          <Link to="/bookings" className="btn btn-ghost btn-sm">
            <ArrowLeft size={15} /> Back to My Bookings
          </Link>
          <div className="step-tracker">
            <span className="step-chip current">1. Return Photos</span>
            <span className="step-chip">2. Fuel &amp; Odometer</span>
            <span className="step-chip">3. Digital Receipt</span>
          </div>
        </div>

        <form onSubmit={handleNext} className="stack-lg">
          <section className="card stack-md">
            <div className="row-between">
              <div>
                <h2 style={{ margin: 0, fontSize: 18, color: 'var(--navy-900)' }}>
                  Four-Side Return Walkaround
                </h2>
                <p style={{ margin: '4px 0 0', fontSize: 13, color: 'var(--slate-500)' }}>
                  Upload post-trip photos for {vehicle.name}. Pickup baseline
                  thumbnails are shown on each card for comparison.
                </p>
              </div>
              <ClipboardCheck size={22} color="var(--blue-600)" />
            </div>

            <div className="alert-info">
              <span>
                <strong>Side-by-Side Comparison:</strong> Your pickup baseline photos
                are shown alongside your return photos. Any detected condition changes are
                reviewed manually before any charges are finalized.
              </span>
            </div>

            <FourSidePhotoUploader
              sidePhotos={sidePhotos}
              onSelectSideFile={performUpload}
              onRetrySideUpload={handleRetrySide}
              onRemoveSidePhoto={handleRemoveSide}
              baselinePhotos={freshBaselinePhotos || booking.pickupInspection?.photos || null}
              fallbackSampleImage={vehicle.image}
              allowDemoFill={appMode === 'demo'}
              onDemoFill={handleDemoFill}
              errorMessage={error}
              loadingSaved={loadingSaved}
            />
          </section>

          <section className="card stack-md">
            <h2 style={{ margin: 0, fontSize: 17, color: 'var(--navy-900)' }}>
              Post-Trip Condition &amp; Damage Check
            </h2>

            <div className="grid-2" style={{ alignItems: 'center' }}>
              <label
                className="row-gap"
                style={{ fontSize: 14, fontWeight: 600, cursor: 'pointer' }}
              >
                <input
                  type="checkbox"
                  checked={damageReported}
                  onChange={(e) => setDamageReported(e.target.checked)}
                />
                New exterior or interior damage occurred during trip
              </label>

              {damageReported && (
                <div className="field">
                  <label htmlFor="damage-severity">Damage Severity</label>
                  <select
                    id="damage-severity"
                    className="select"
                    value={damageSeverity}
                    onChange={(e) => setDamageSeverity(e.target.value)}
                  >
                    <option value="Minor">Minor (Scuff / Small Scratch)</option>
                    <option value="Moderate">Moderate (Dent / Bumper Mark)</option>
                    <option value="Major">Major (Glass / Structural)</option>
                  </select>
                </div>
              )}
            </div>

            <div className="field">
              <label htmlFor="return-notes">Return Notes</label>
              <textarea
                id="return-notes"
                rows={3}
                className="textarea"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Confirm parking bay location, cabin status, or describe any new incident..."
              />
            </div>

            {mismatchedSides.length > 0 && (
              <div className="alert-error stack-sm" role="alert">
                <div>
                  <strong>Photo Mismatch Error:</strong> Return photo(s) for{' '}
                  <strong>{mismatchedSides.map((m) => m.label).join(', ')}</strong> do not
                  match the pickup baseline vehicle. Replace with matching vehicle photos, or
                  acknowledge below for Fleet Manager review.
                </div>
                <label
                  className="row-gap"
                  style={{ fontSize: 13, fontWeight: 600, cursor: 'pointer' }}
                >
                  <input
                    type="checkbox"
                    checked={mismatchAck}
                    onChange={(e) => setMismatchAck(e.target.checked)}
                  />
                  Confirm same vehicle — route mismatched photos for manual Admin review
                </label>
              </div>
            )}

            <div className="row-between">
              <Link to="/bookings" className="btn btn-secondary">
                Cancel
              </Link>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={uploadedCount < 4}
                title={
                  uploadedCount < 4
                    ? `Upload all 4 sides first (${uploadedCount}/4 uploaded)`
                    : 'Proceed to Fuel & Odometer'
                }
              >
                Continue to Fuel &amp; Odometer ({uploadedCount}/4) <ArrowRight size={16} />
              </button>
            </div>
          </section>
        </form>
      </div>
    </AppLayout>
  )
}
