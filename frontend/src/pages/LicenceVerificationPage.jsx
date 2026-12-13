import { CheckCircle2, FileUp, IdCard, ShieldAlert } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { AppLayout } from '../components/AppLayout'
import { StatusBadge } from '../components/StatusBadge'
import { useRental } from '../context/useRental'
import {
  fetchMyLicenceApi,
  submitLicenceApi,
  uploadLicenceImageApi,
} from '../services/api'

export function LicenceVerificationPage() {
  const { accessToken, appMode, showToast } = useRental()
  const [licenceNumber, setLicenceNumber] = useState('')
  const [country, setCountry] = useState('US')
  const [expiryDate, setExpiryDate] = useState('2028-12-31')
  const [frontPath, setFrontPath] = useState('')
  const [backPath, setBackPath] = useState('')
  const [frontPreview, setFrontPreview] = useState('')
  const [backPreview, setBackPreview] = useState('')
  const [simulateInstant, setSimulateInstant] = useState(true)
  const [record, setRecord] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const frontInputRef = useRef(null)
  const backInputRef = useRef(null)

  useEffect(() => {
    if (appMode !== 'live' || !accessToken) return
    fetchMyLicenceApi(accessToken)
      .then((res) => {
        if (res) setRecord(res)
      })
      .catch(() => {})
  }, [appMode, accessToken])

  const handleImageUpload = async (side, file) => {
    if (!file) return
    const previewUrl = URL.createObjectURL(file)
    if (side === 'front') setFrontPreview(previewUrl)
    else setBackPreview(previewUrl)

    if (appMode !== 'live' || !accessToken) {
      const demoPath = `demo/${side}-${file.name}`
      if (side === 'front') setFrontPath(demoPath)
      else setBackPath(demoPath)
      showToast(`Demo licence ${side} preview loaded`)
      return
    }

    try {
      const res = await uploadLicenceImageApi(accessToken, side, file)
      if (side === 'front') setFrontPath(res.path)
      else setBackPath(res.path)
      showToast(`Uploaded licence ${side} photo securely`)
    } catch (err) {
      setError(err.message || `Failed to upload ${side} licence photo.`)
    }
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    if (!licenceNumber.trim() || licenceNumber.trim().length < 4) {
      setError('Enter a valid driving licence number (at least 4 characters).')
      return
    }
    if (appMode !== 'live' || !accessToken) {
      const cleaned = licenceNumber.trim()
      const masked = `${'*'.repeat(Math.max(4, cleaned.length - 4))}${cleaned.slice(-4)}`
      setRecord({
        masked_number: masked,
        issuing_country: country,
        expiry_date: expiryDate,
        verification_status: simulateInstant ? 'verified_simulated' : 'pending',
        verification_mode: 'simulated',
        notice: 'Offline Demo Sandbox — simulated driving licence verification.',
        notes: 'Demo verification record generated locally.',
      })
      showToast('Simulated demo licence verification saved')
      return
    }

    setLoading(true)
    try {
      const saved = await submitLicenceApi(accessToken, {
        licence_number: licenceNumber.trim(),
        issuing_country: country,
        expiry_date: expiryDate,
        front_photo_path: frontPath || null,
        back_photo_path: backPath || null,
        simulate_instant_verify: simulateInstant,
      })
      setRecord(saved)
      setLicenceNumber('')
      showToast(`Licence status: ${saved.verification_status}`)
    } catch (err) {
      setError(err.message || 'Driving licence submission failed.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <AppLayout
      title="Driving Licence Verification"
      subtitle="Verify your licence online before heading to your assigned vehicle bay"
    >
      <div className="stack-lg">
        <div
          className="card"
          style={{ background: 'var(--blue-50)', borderColor: 'var(--blue-100)' }}
        >
          <div className="row-gap">
            <IdCard size={18} color="var(--blue-600)" />
            <div style={{ fontSize: 13, color: 'var(--navy-900)' }}>
              <strong>Simulated Verification Mode:</strong> Raw licence numbers are
              masked (e.g. <code>****7766</code>) and excluded from backend logs. Provider
              adapter stays extensible for authorized DMV/KYC integrations.
            </div>
          </div>
        </div>

        {error && (
          <div className="alert-error">
            <ShieldAlert size={16} />
            <span>{error}</span>
          </div>
        )}

        {record && (
          <section className="card stack-sm">
            <div className="row-between">
              <div className="row-gap">
                <CheckCircle2 size={18} color="var(--emerald-700)" />
                <h3 style={{ margin: 0, color: 'var(--navy-900)' }}>
                  Current Licence Record ({record.masked_number})
                </h3>
              </div>
              <StatusBadge status={record.verification_status} />
            </div>
            <div className="grid-3" style={{ fontSize: 13, color: 'var(--slate-600)' }}>
              <div>Country: <strong>{record.issuing_country}</strong></div>
              <div>Expiry: <strong>{record.expiry_date}</strong></div>
              <div>Mode: <strong>{record.verification_mode}</strong></div>
            </div>
            {record.notes && (
              <div style={{ fontSize: 13, color: 'var(--slate-700)' }}>{record.notes}</div>
            )}
          </section>
        )}

        <form className="card stack-md" onSubmit={handleSubmit}>
          <h3 style={{ margin: 0, color: 'var(--navy-900)' }}>
            Submit / Update Driving Licence
          </h3>

          <div className="grid-3">
            <label className="stack-xs">
              <span className="field-label">Licence Number</span>
              <input
                className="input"
                type="password"
                autoComplete="off"
                placeholder="Enter licence number"
                value={licenceNumber}
                onChange={(e) => setLicenceNumber(e.target.value)}
                required
              />
            </label>

            <label className="stack-xs">
              <span className="field-label">Issuing Country / Code</span>
              <input
                className="input"
                value={country}
                maxLength={12}
                onChange={(e) => setCountry(e.target.value.toUpperCase())}
                required
              />
            </label>

            <label className="stack-xs">
              <span className="field-label">Expiry Date</span>
              <input
                className="input"
                type="date"
                value={expiryDate}
                onChange={(e) => setExpiryDate(e.target.value)}
                required
              />
            </label>
          </div>

          <div className="grid-2">
            <div className="card stack-sm" style={{ background: 'var(--slate-50)' }}>
              <div className="field-label">Front of Driving Licence</div>
              {frontPreview && (
                <img
                  src={frontPreview}
                  alt="Licence front preview"
                  style={{ width: '100%', maxHeight: 160, objectFit: 'cover', borderRadius: 8 }}
                />
              )}
              <input
                ref={frontInputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                style={{ display: 'none' }}
                onChange={(e) => {
                  handleImageUpload('front', e.target.files?.[0])
                  e.target.value = ''
                }}
              />
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                style={{ width: 'fit-content' }}
                onClick={() => frontInputRef.current?.click()}
              >
                <FileUp size={15} /> Upload Front Image
              </button>
            </div>

            <div className="card stack-sm" style={{ background: 'var(--slate-50)' }}>
              <div className="field-label">Back of Driving Licence</div>
              {backPreview && (
                <img
                  src={backPreview}
                  alt="Licence back preview"
                  style={{ width: '100%', maxHeight: 160, objectFit: 'cover', borderRadius: 8 }}
                />
              )}
              <input
                ref={backInputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                style={{ display: 'none' }}
                onChange={(e) => {
                  handleImageUpload('back', e.target.files?.[0])
                  e.target.value = ''
                }}
              />
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                style={{ width: 'fit-content' }}
                onClick={() => backInputRef.current?.click()}
              >
                <FileUp size={15} /> Upload Back Image
              </button>
            </div>
          </div>

          <label className="row-gap" style={{ fontSize: 13 }}>
            <input
              type="checkbox"
              checked={simulateInstant}
              onChange={(e) => setSimulateInstant(e.target.checked)}
            />
            <span>Run Instant Simulated Verification (uncheck to queue manual admin review)</span>
          </label>

          <div>
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? 'Submitting...' : 'Submit Licence Verification'}
            </button>
          </div>
        </form>
      </div>
    </AppLayout>
  )
}
