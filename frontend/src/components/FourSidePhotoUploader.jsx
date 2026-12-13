import {
  AlertTriangle,
  Camera,
  CheckCircle2,
  Loader2,
  RefreshCw,
  RotateCw,
  Sparkles,
  Trash2,
  Upload,
} from 'lucide-react'
import { useState } from 'react'
import { INSPECTION_SIDES } from '../data/mockData'
import { formatISTTime } from '../utils/datetime'

const ACCEPTED_MIME_TYPES = new Set([
  'image/png',
  'image/jpeg',
  'image/jpg',
  'image/webp',
])
const ACCEPTED_EXTENSIONS = ['.png', '.jpg', '.jpeg', '.webp']
const MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024 // 10 MB

function hasAcceptedExtension(filename) {
  const lower = String(filename || '').toLowerCase()
  return ACCEPTED_EXTENSIONS.some((ext) => lower.endsWith(ext))
}

function readPreviewDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => reject(new Error('Could not generate image preview.'))
    reader.readAsDataURL(file)
  })
}

function SidePhotoSlot({
  side,
  value,
  baselinePhoto,
  onSelectSideFile,
  onRetrySideUpload,
  onRemoveSidePhoto,
}) {
  const [localError, setLocalError] = useState('')
  const inputId = `inspection-photo-input-${side.key}`

  const handleFileChange = async (event) => {
    const inputEl = event.target
    const file = inputEl.files?.[0]
    if (!file) {
      // User cancelled native file picker — keep any previously uploaded photo intact.
      return
    }

    const mimeOk = file.type ? ACCEPTED_MIME_TYPES.has(file.type.toLowerCase()) : false
    const extOk = hasAcceptedExtension(file.name)
    if (!mimeOk && !extOk) {
      setLocalError('Unsupported format. Please choose a PNG, JPG, JPEG, or WEBP image.')
      inputEl.value = ''
      return
    }
    if (file.size <= 0) {
      setLocalError('Selected file appears empty. Please choose a valid image.')
      inputEl.value = ''
      return
    }
    if (file.size > MAX_FILE_SIZE_BYTES) {
      setLocalError('Image exceeds the 10 MB maximum file size limit.')
      inputEl.value = ''
      return
    }

    setLocalError('')
    try {
      const preview = await readPreviewDataUrl(file)
      // Reset after reading so re-selecting the exact same filename later triggers onChange.
      inputEl.value = ''
      await onSelectSideFile?.(side.key, {
        file,
        name: file.name,
        sizeKb: Math.max(1, Math.round(file.size / 1024)),
        preview,
      })
    } catch {
      inputEl.value = ''
      setLocalError('Failed to read the selected image. Please try again.')
    }
  }

  const isUploading = value?.uploadStatus === 'uploading'
  const isUploaded = value?.uploadStatus === 'uploaded' && Boolean(value?.preview)
  const displayError = localError || value?.error || ''
  const triggerLabel = isUploading
    ? 'Uploading...'
    : isUploaded
      ? 'Replace Photo'
      : 'Upload Photo'

  return (
    <div
      className={`photo-slot ${isUploaded ? 'uploaded' : ''}`}
      data-testid={`photo-slot-${side.key}`}
    >
      <div className="row-between">
        <div>
          <div style={{ fontWeight: 700, fontSize: 15, color: 'var(--navy-900)' }}>
            {side.label}
          </div>
          <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>{side.hint}</div>
        </div>
        {isUploading ? (
          <span className="badge badge-pending">
            <Loader2 size={13} className="spin" /> Uploading...
          </span>
        ) : isUploaded ? (
          <span className="badge badge-available">
            <CheckCircle2 size={13} /> Uploaded
          </span>
        ) : value?.uploadStatus === 'error' || displayError ? (
          <span className="badge badge-danger">
            <AlertTriangle size={13} /> Failed
          </span>
        ) : (
          <span className="badge badge-pending">Required</span>
        )}
      </div>

      {baselinePhoto?.preview && (
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            padding: '8px 10px',
            borderRadius: 8,
            background: 'var(--blue-50)',
            border: '1px solid var(--blue-100)',
            fontSize: 12,
          }}
        >
          <img
            src={baselinePhoto.preview}
            alt={`Pickup ${side.label}`}
            style={{ width: 44, height: 28, objectFit: 'cover', borderRadius: 4 }}
          />
          <div>
            <strong>Pickup Baseline:</strong> {baselinePhoto.name || `${side.key}.jpg`}
          </div>
        </div>
      )}

      <div className="photo-preview-box">
        {value?.preview ? (
          <img src={value.preview} alt={`${side.label} preview`} />
        ) : (
          <div style={{ textAlign: 'center', color: 'var(--slate-500)', padding: 16 }}>
            <Camera size={28} style={{ marginBottom: 6, opacity: 0.6 }} />
            <div style={{ fontSize: 12, fontWeight: 600 }}>No photo selected</div>
            <div style={{ fontSize: 11 }}>PNG, JPG, JPEG or WEBP · max 10 MB</div>
          </div>
        )}
      </div>

      {displayError && (
        <div className="field-error" role="alert">
          {displayError}
        </div>
      )}

      {value?.name && (
        <div style={{ fontSize: 12, color: 'var(--slate-600)' }}>
          <strong>{value.name}</strong>
          {value.sizeKb ? ` · ${value.sizeKb} KB` : ''}
          {isUploading
            ? ' · Uploading to storage...'
            : isUploaded
              ? ' · Photo saved successfully'
              : ''}
          {isUploaded && value.uploadedAt
            ? ` · ${formatISTTime(value.uploadedAt)}`
            : ''}
        </div>
      )}

      <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
        <div className="row-gap" style={{ flexWrap: 'wrap' }}>
          <div
            className={`btn btn-sm ${isUploaded ? 'btn-secondary' : 'btn-primary'} upload-trigger ${isUploading ? 'is-disabled' : ''}`}
          >
            <span className="upload-trigger-label">
              {isUploading ? (
                <Loader2 size={14} className="spin" />
              ) : isUploaded ? (
                <RotateCw size={14} />
              ) : (
                <Upload size={14} />
              )}
              <span>{triggerLabel}</span>
            </span>
            <input
              id={inputId}
              data-testid={`upload-input-${side.key}`}
              type="file"
              accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp,image/*"
              className="upload-native-input"
              aria-label={`${triggerLabel} - ${side.label}`}
              disabled={isUploading}
              onChange={handleFileChange}
            />
          </div>

          <div
            className={`btn btn-sm btn-secondary upload-trigger ${isUploading ? 'is-disabled' : ''}`}
            title="Capture directly using mobile camera on Android or iOS"
          >
            <span className="upload-trigger-label">
              <Camera size={14} />
              <span>Camera</span>
            </span>
            <input
              type="file"
              accept="image/*"
              capture="environment"
              className="upload-native-input"
              aria-label={`Capture camera photo - ${side.label}`}
              disabled={isUploading}
              onChange={handleFileChange}
            />
          </div>

          {value?.uploadStatus === 'error' && value?.file && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => onRetrySideUpload?.(side.key)}
            >
              <RefreshCw size={14} /> Retry Upload
            </button>
          )}
        </div>

        {(isUploaded || value?.preview) && !isUploading && (
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => {
              setLocalError('')
              onRemoveSidePhoto?.(side.key)
            }}
            aria-label={`Remove ${side.label}`}
          >
            <Trash2 size={14} /> Remove
          </button>
        )}
      </div>
    </div>
  )
}

export function FourSidePhotoUploader({
  sidePhotos = {},
  onSelectSideFile,
  onRetrySideUpload,
  onRemoveSidePhoto,
  baselinePhotos = null,
  onDemoFill = null,
  allowDemoFill = false,
  errorMessage = '',
  loadingSaved = false,
}) {
  const uploadedCount = INSPECTION_SIDES.filter(
    (side) => sidePhotos[side.key]?.uploadStatus === 'uploaded',
  ).length

  const uploadingCount = INSPECTION_SIDES.filter(
    (side) => sidePhotos[side.key]?.uploadStatus === 'uploading',
  ).length

  const progressPct = Math.round((uploadedCount / INSPECTION_SIDES.length) * 100)

  return (
    <div className="stack-md">
      <div className="stack-sm">
        <div className="row-between">
          <div className="row-gap">
            <span
              className={`badge ${uploadedCount === 4 ? 'badge-available' : 'badge-pending'}`}
              data-testid="upload-progress-badge"
            >
              {uploadedCount}/4 sides uploaded
            </span>
            {uploadingCount > 0 && (
              <span style={{ fontSize: 12, color: 'var(--blue-600)', fontWeight: 600 }}>
                Uploading {uploadingCount} file{uploadingCount > 1 ? 's' : ''}...
              </span>
            )}
            {loadingSaved && (
              <span style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                Checking saved inspection photos...
              </span>
            )}
            <span style={{ fontSize: 13, color: 'var(--slate-500)' }}>
              All four exterior sides must be uploaded before continuing.
            </span>
          </div>

          {allowDemoFill && typeof onDemoFill === 'function' && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={onDemoFill}>
              <Sparkles size={15} /> Autofill Demo Photos
            </button>
          )}
        </div>

        <div
          style={{
            height: 6,
            borderRadius: 999,
            background: 'var(--slate-200)',
            overflow: 'hidden',
          }}
          aria-label={`Upload progress ${progressPct}%`}
        >
          <div
            style={{
              width: `${progressPct}%`,
              height: '100%',
              background: uploadedCount === 4 ? 'var(--emerald-700)' : 'var(--blue-600)',
              transition: 'width 0.2s ease',
            }}
          />
        </div>
      </div>

      {errorMessage && <div className="alert-error">{errorMessage}</div>}

      <div className="inspection-grid">
        {INSPECTION_SIDES.map((side) => (
          <SidePhotoSlot
            key={side.key}
            side={side}
            value={sidePhotos[side.key]}
            baselinePhoto={baselinePhotos?.[side.key]}
            onSelectSideFile={onSelectSideFile}
            onRetrySideUpload={onRetrySideUpload}
            onRemoveSidePhoto={onRemoveSidePhoto}
          />
        ))}
      </div>
    </div>
  )
}