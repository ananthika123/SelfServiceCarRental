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

export function PickupInspectionPage() {
  const { bookingId } = useParams()
  const {
    appMode,
    accessToken,
    bookings,
    vehicles,
    pickupDrafts,
    savePickupDraft,
    showToast,
  } = useRental()
  const navigate = useNavigate()

  const booking = bookings.find((b) => b.id === bookingId || b.bookingCode === bookingId)
  const vehicle = booking
    ? vehicles.find((v) => v.id === booking.vehicleId)
    : null
  const existingDraft = booking ? pickupDrafts[booking.id] : pickupDrafts[bookingId]

  // Dedicated independent controlled state per vehicle side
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

  const [notes, setNotes] = useState(() => existingDraft?.notes || '')
  const [damageReported, setDamageReported] = useState(
    () => Boolean(existingDraft?.damageReported),
  )
  const [error, setError] = useState('')
  const [hydratedKey, setHydratedKey] = useState('')
  const loadingSaved =
    appMode === 'live' &&
    Boolean(accessToken && booking?.id) &&
    hydratedKey !== `${booking?.id}:pickup`

  const setSideState = useCallback((sideKey, nextVal) => {
    if (sideKey === 'front') setFrontPhoto(nextVal)
    else if (sideKey === 'rear') setRearPhoto(nextVal)
    else if (sideKey === 'left') setLeftPhoto(nextVal)
    else if (sideKey === 'right') setRightPhoto(nextVal)
  }, [])

  // Restore saved photos from backend / Supabase Storage across page refreshes
  useEffect(() => {
    if (appMode !== 'live' || !accessToken || !booking?.id) return
    let cancelled = false
    const key = `${booking.id}:pickup`
    fetchInspectionPhotosApi(accessToken, booking.id, 'pickup')
      .then((res) => {
        if (cancelled) return
        const remote = res?.photos || {}
        const restored = {}
        if (remote.front) {
          restored.front = mapRemoteRefToPhotoState(remote.front)
          setFrontPhoto(restored.front)
        }
        if (remote.rear) {
          restored.rear = mapRemoteRefToPhotoState(remote.rear)
          setRearPhoto(restored.rear)
        }
        if (remote.left) {
          restored.left = mapRemoteRefToPhotoState(remote.left)
          setLeftPhoto(restored.left)
        }
        if (remote.right) {
          restored.right = mapRemoteRefToPhotoState(remote.right)
          setRightPhoto(restored.right)
        }
        if (Object.keys(restored).length > 0) {
          savePickupDraft(booking.id, {
            photos: restored,
            notes: existingDraft?.notes || '',
            damageReported: Boolean(existingDraft?.damageReported),
          })
        }
      })
      .catch((err) => {
        if (!cancelled) {
          console.warn('Could not restore pickup inspection photos:', err)
          setError('Could not restore previously saved photos. Please refresh or re-upload if missing.')
        }
      })
      .finally(() => {
        if (!cancelled) setHydratedKey(key)
      })
    return () => {
      cancelled = true
    }
  }, [appMode, accessToken, booking?.id, savePickupDraft, existingDraft?.notes, existingDraft?.damageReported])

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
        const nextEntry = {
          file,
          name,
          sizeKb,
          preview,
          uploadedAt: new Date().toISOString(),
          uploadStatus: 'uploaded',
        }
        setSideState(sideKey, nextEntry)
        const nextPhotos = { ...sidePhotosRef.current, [sideKey]: nextEntry }
        sidePhotosRef.current = nextPhotos
        savePickupDraft(booking.id, {
          photos: nextPhotos,
          notes: notes.trim(),
          damageReported,
        })
        showToast(`Demo ${sideKey} photo ready`)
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
          stage: 'pickup',
          side: sideKey,
          file,
        })
        const uploadedEntry = {
          file,
          name: ref.filename || name,
          sizeKb,
          preview,
          uploadedAt: ref.uploaded_at || new Date().toISOString(),
          uploadStatus: 'uploaded',
          ref,
        }
        setSideState(sideKey, uploadedEntry)
        const nextPhotos = { ...sidePhotosRef.current, [sideKey]: uploadedEntry }
        sidePhotosRef.current = nextPhotos
        savePickupDraft(booking.id, {
          photos: nextPhotos,
          notes: notes.trim(),
          damageReported,
        })
      } catch (err) {
        console.warn('Pickup photo upload error:', err)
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
    [appMode, accessToken, booking, notes, damageReported, savePickupDraft, setSideState, showToast],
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
      const nextPhotos = { ...sidePhotosRef.current, [sideKey]: null }
      sidePhotosRef.current = nextPhotos
      if (booking?.id) {
        savePickupDraft(booking.id, {
          photos: nextPhotos,
          notes: notes.trim(),
          damageReported,
        })
      }
      setError('')
      if (appMode === 'live' && accessToken && booking?.id) {
        await deleteInspectionPhotoApi(accessToken, booking.id, {
          stage: 'pickup',
          side: sideKey,
        }).catch(() => {})
      }
    },
    [appMode, accessToken, booking, notes, damageReported, savePickupDraft, setSideState],
  )

  const handleDemoFill = useCallback(() => {
    if (!vehicle?.image || !booking?.id) return
    const nextPhotos = { ...sidePhotosRef.current }
    for (const side of INSPECTION_SIDES) {
      const entry = {
        name: `demo-${side.key}-angle.jpg`,
        sizeKb: 142,
        preview: vehicle.image,
        uploadedAt: new Date().toISOString(),
        uploadStatus: 'uploaded',
      }
      nextPhotos[side.key] = entry
      setSideState(side.key, entry)
    }
    sidePhotosRef.current = nextPhotos
    savePickupDraft(booking.id, {
      photos: nextPhotos,
      notes: notes.trim(),
      damageReported,
    })
  }, [booking, notes, damageReported, savePickupDraft, setSideState, vehicle])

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

  if (booking.status !== 'Reserved') {
    return (
      <AppLayout title="Four-Side Vehicle Inspection" subtitle={`${booking.bookingCode || booking.id} · ${vehicle.name}`}>
        <div className="card stack-md">
          <h2 style={{ margin: 0, color: 'var(--navy-900)' }}>
            {booking.status === 'Active'
              ? 'Pickup inspection already completed'
              : `Pickup inspection unavailable (${booking.status})`}
          </h2>
          <p style={{ margin: 0, color: 'var(--slate-600)' }}>
            {booking.status === 'Active'
              ? 'Vehicle inspection has already been completed and your rental is active.'
              : 'Pickup inspection can only be completed for confirmed reservations.'}
          </p>
          <div className="row-gap">
            <Link to={`/bookings/${booking.id}`} className="btn btn-primary">
              View Booking Details
            </Link>
            {booking.status === 'Active' && (
              <Link to={`/bookings/${booking.id}/return-inspection`} className="btn btn-secondary">
                Go to Return Inspection
              </Link>
            )}
          </div>
        </div>
      </AppLayout>
    )
  }

  const handleContinue = (e) => {
    e.preventDefault()
    const missing = INSPECTION_SIDES.filter(
      (side) => sidePhotos[side.key]?.uploadStatus !== 'uploaded',
    )
    if (missing.length > 0) {
      setError(
        `All 4 side photos must be successfully uploaded before completing pickup (remaining: ${missing.map((m) => m.label).join(', ')}).`,
      )
      return
    }
    if (damageReported && notes.trim().length < 5) {
      setError('Please describe the pre-existing damage in the notes field.')
      return
    }

    setError('')
    savePickupDraft(booking.id, {
      photos: sidePhotos,
      notes: notes.trim(),
      damageReported,
    })
    navigate(`/bookings/${booking.id}/pickup-confirmation`)
  }

  return (
    <AppLayout
      title="Four-Side Vehicle Inspection"
      subtitle={`${booking.bookingCode || booking.id} · ${vehicle.name} (${vehicle.plate})`}
    >
      <div className="stack-lg">
        <div className="row-between">
          <Link to="/bookings" className="btn btn-ghost btn-sm">
            <ArrowLeft size={15} /> Back to My Bookings
          </Link>

          <div className="step-tracker">
            <span className="step-chip current">1. Four-Side Photos</span>
            <span className="step-chip">2. Pickup Confirmation</span>
          </div>
        </div>

        <section className="card">
          <div className="grid-3">
            <div>
              <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>Booking</div>
              <div className="tabular" style={{ fontWeight: 700 }}>
                {booking.bookingCode || booking.id} · Code {booking.pickupCode}
              </div>
            </div>
            <div>
              <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>Vehicle</div>
              <div style={{ fontWeight: 700 }}>
                {vehicle.name} ({vehicle.plate})
              </div>
            </div>
            <div>
              <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                Pickup Location &amp; Window
              </div>
              <div className="tabular" style={{ fontWeight: 600 }}>
                {booking.pickupLocation || booking.pickupHub} · {booking.pickupDate}{' '}
                {booking.pickupTime || '10:00'}
              </div>
            </div>
          </div>
        </section>

        <form onSubmit={handleContinue} className="stack-lg">
          <section className="card stack-md">
            <div className="row-between">
              <div>
                <h2 style={{ margin: 0, fontSize: 18, color: 'var(--navy-900)' }}>
                  Capture Pre-Trip Exterior Condition
                </h2>
                <p style={{ margin: '4px 0 0', fontSize: 13, color: 'var(--slate-500)' }}>
                  Walk around the {vehicle.name} at {booking.pickupHub} and
                  upload clear photos of all four sides.
                </p>
              </div>
              <ClipboardCheck size={22} color="var(--blue-600)" />
            </div>

            <FourSidePhotoUploader
              sidePhotos={sidePhotos}
              onSelectSideFile={performUpload}
              onRetrySideUpload={handleRetrySide}
              onRemoveSidePhoto={handleRemoveSide}
              fallbackSampleImage={vehicle.image}
              allowDemoFill={appMode === 'demo'}
              onDemoFill={handleDemoFill}
              errorMessage={error}
              loadingSaved={loadingSaved}
            />
          </section>

          <section className="card stack-md">
            <h2 style={{ margin: 0, fontSize: 17, color: 'var(--navy-900)' }}>
              Exterior Condition Notes
            </h2>

            <label
              className="row-gap"
              style={{ fontSize: 14, fontWeight: 600, cursor: 'pointer' }}
            >
              <input
                type="checkbox"
                checked={damageReported}
                onChange={(e) => setDamageReported(e.target.checked)}
              />
              Report pre-existing scratch, dent, or windshield mark
            </label>

            <div className="field">
              <label htmlFor="pickup-notes">Inspection Notes</label>
              <textarea
                id="pickup-notes"
                rows={3}
                className="textarea"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Note any pre-existing wear, tire condition, or cabin cleanliness..."
              />
            </div>

            <div className="row-between">
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  savePickupDraft(booking.id, {
                    photos: sidePhotosRef.current,
                    notes: notes.trim(),
                    damageReported,
                  })
                  navigate('/bookings')
                }}
              >
                Save &amp; Exit
              </button>
              <button
                type="submit"
                className="btn btn-primary"
                disabled={uploadedCount < 4}
                title={
                  uploadedCount < 4
                    ? `Upload all 4 sides first (${uploadedCount}/4 uploaded)`
                    : 'Proceed to Pickup Confirmation'
                }
              >
                Continue to Pickup Confirmation ({uploadedCount}/4) <ArrowRight size={16} />
              </button>
            </div>
          </section>
        </form>
      </div>
    </AppLayout>
  )
}
