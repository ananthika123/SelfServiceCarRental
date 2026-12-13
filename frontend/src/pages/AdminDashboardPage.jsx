import {
  AlertTriangle,
  CarFront,
  CheckCircle2,
  ClipboardList,
  CreditCard,
  Eye,
  FileText,
  IndianRupee,
  Pencil,
  Plus,
  RefreshCw,
  Trash2,
  Users,
} from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { AppLayout } from '../components/AppLayout'
import { AdminOperationsPanels } from '../components/AdminOperationsPanels'
import { StatCard } from '../components/StatCard'
import { StatusBadge } from '../components/StatusBadge'
import { useRental } from '../context/useRental'
import { INSPECTION_SIDES, RENTAL_HUBS } from '../data/mockData'
import { formatINR } from '../utils/currency'

const VEHICLE_STATUSES = ['Available', 'Booked', 'Active', 'Maintenance', 'Unavailable']
const VEHICLE_IMAGE_PRESETS = [
  { label: 'Compact Hatchback (Slate)', value: '/vehicles/compact-slate.jpg' },
  { label: 'Executive Sedan (Silver)', value: '/vehicles/sedan-silver.jpg' },
  { label: 'Compact SUV (Blue)', value: '/vehicles/hybrid-blue.jpg' },
  { label: 'Premium Black (Sedan/SUV)', value: '/vehicles/luxury-black.jpg' },
  { label: 'Highway SUV (Navy)', value: '/vehicles/suv-navy.jpg' },
  { label: 'Electric SUV (White)', value: '/vehicles/ev-white.jpg' },
]

export function AdminDashboardPage() {
  const {
    appMode,
    user,
    vehicles,
    bookings,
    payments,
    updateVehicleStatus,
    editVehicle,
    createVehicle,
    deleteVehicle,
    updateBookingStatus,
    updateReceiptReview,
    adminUpdatePaymentStatus,
    syncLegacyInrPricing,
    updateCategoryPricingRule,
  } = useRental()

  const [showAddForm, setShowAddForm] = useState(false)
  const [editingVehicle, setEditingVehicle] = useState(null)
  const [deletingVehicle, setDeletingVehicle] = useState(null)
  const [reviewingBooking, setReviewingBooking] = useState(null)
  const [authorizedDamage, setAuthorizedDamage] = useState('0')
  const [adminError, setAdminError] = useState('')
  const [syncingPricing, setSyncingPricing] = useState(false)
  const [showPricingConfig, setShowPricingConfig] = useState(false)
  const [categoryRateForm, setCategoryRateForm] = useState({
    category: 'SUV',
    dailyRate: '3499',
    depositAmount: '7500',
    applyToFleet: true,
  })
  const [newVehicle, setNewVehicle] = useState({
    name: '',
    category: 'SUV',
    fuel_type: 'Petrol',
    daily_rate: '2999',
    hub: RENTAL_HUBS[0],
    plate: '',
    odometer_km: '1200',
    image_url: '/vehicles/sedan-silver.jpg',
  })

  const activeTrips = bookings.filter((b) => b.status === 'Active').length
  const flaggedReturns = bookings.filter(
    (b) => b.receipt?.reviewStatus === 'Flagged',
  ).length
  const totalRevenue = bookings.reduce(
    (sum, b) => sum + (b.receipt?.totalAmount || 0),
    0,
  )
  const completedCount = bookings.filter((b) => b.status === 'Completed').length
  const cancelledCount = bookings.filter((b) => b.status === 'Cancelled').length
  const reservedCount = bookings.filter((b) => b.status === 'Reserved').length

  const customerSummaries = Object.values(
    bookings.reduce((acc, b) => {
      const key = b.customerEmail || b.customerName || 'Unknown'
      if (!acc[key]) {
        acc[key] = {
          key,
          name: b.customerName || 'Customer',
          email: b.customerEmail || 'Verified Account',
          totalBookings: 0,
          activeOrReserved: 0,
          totalSpend: 0,
        }
      }
      acc[key].totalBookings += 1
      if (b.status === 'Active' || b.status === 'Reserved') {
        acc[key].activeOrReserved += 1
      }
      acc[key].totalSpend += b.receipt?.totalAmount ?? (b.estimatedTotal || 0)
      return acc
    }, {}),
  )

  const handleCreateVehicle = async (e) => {
    e.preventDefault()
    setAdminError('')
    if (!newVehicle.name.trim() || !newVehicle.plate.trim()) {
      setAdminError('Vehicle name and plate are required.')
      return
    }
    try {
      await createVehicle({
        name: newVehicle.name.trim(),
        category: newVehicle.category,
        fuel_type: newVehicle.fuel_type,
        daily_rate: Number(newVehicle.daily_rate),
        hub: newVehicle.hub.trim(),
        plate: newVehicle.plate.trim().toUpperCase(),
        odometer_km: Number(newVehicle.odometer_km || 0),
        image_url: newVehicle.image_url,
      })
      setShowAddForm(false)
      setNewVehicle({ ...newVehicle, name: '', plate: '' })
    } catch (err) {
      setAdminError(err.message || 'Failed to add vehicle.')
    }
  }

  const handleSaveEdit = async (e) => {
    e.preventDefault()
    if (!editingVehicle) return
    setAdminError('')
    try {
      await editVehicle(editingVehicle.id, {
        name: editingVehicle.name.trim(),
        category: editingVehicle.category,
        fuel_type: editingVehicle.fuelType,
        daily_rate: Number(editingVehicle.dailyRate),
        hub: editingVehicle.hub.trim(),
        status: editingVehicle.status,
      })
      setEditingVehicle(null)
    } catch (err) {
      setAdminError(err.message || 'Failed to update vehicle details.')
    }
  }

  const handleStatusChange = async (vehicleId, nextStatus) => {
    setAdminError('')
    try {
      await updateVehicleStatus(vehicleId, nextStatus)
    } catch (err) {
      setAdminError(err.message || 'Failed to update vehicle status.')
    }
  }

  const handleConfirmDeleteVehicle = async () => {
    if (!deletingVehicle) return
    setAdminError('')
    try {
      await deleteVehicle(deletingVehicle.id)
      setDeletingVehicle(null)
    } catch (err) {
      setAdminError(err.message || 'Unable to delete vehicle.')
      setDeletingVehicle(null)
    }
  }

  const handleBookingStatusChange = async (bookingId, nextStatus, reason) => {
    setAdminError('')
    try {
      await updateBookingStatus(bookingId, nextStatus, reason)
    } catch (err) {
      setAdminError(err.message || 'Failed to update booking status.')
    }
  }

  const handleReviewChange = async (bookingId, reviewStatus, damageCharge = null) => {
    setAdminError('')
    try {
      await updateReceiptReview(bookingId, reviewStatus, damageCharge)
      setReviewingBooking(null)
    } catch (err) {
      setAdminError(err.message || 'Failed to update receipt review.')
    }
  }

  const handleSyncInrPricing = async () => {
    setAdminError('')
    setSyncingPricing(true)
    try {
      await syncLegacyInrPricing()
    } catch (err) {
      setAdminError(err.message || 'Could not sync legacy INR vehicle pricing.')
    } finally {
      setSyncingPricing(false)
    }
  }

  const handleSaveCategoryRate = async (e) => {
    e.preventDefault()
    setAdminError('')
    try {
      await updateCategoryPricingRule(categoryRateForm)
      setShowPricingConfig(false)
    } catch (err) {
      setAdminError(err.message || 'Could not update category pricing.')
    }
  }

  const handleAdminPaymentChange = async (paymentId, bookingId, nextStatus) => {
    setAdminError('')
    try {
      await adminUpdatePaymentStatus(paymentId, {
        bookingId,
        paymentStatus: nextStatus,
        notes:
          nextStatus === 'Successful'
            ? 'Marked paid at pickup desk by Fleet Admin'
            : 'Marked refunded by Fleet Admin',
      })
    } catch (err) {
      setAdminError(err.message || 'Could not update payment status.')
    }
  }

  const legacyPriceCount = vehicles.filter((v) => Number(v.dailyRate) < 500).length
  const categoryOptions = Array.from(
    new Set([
      'Hatchback',
      'Compact',
      'Sedan',
      'Executive Sedan',
      'SUV',
      'Midsize SUV',
      'Luxury SUV',
      'Electric',
      'Electric SUV',
      ...vehicles.map((v) => v.category).filter(Boolean),
    ]),
  )

  if (appMode === 'live' && user?.role !== 'admin' && user?.role !== 'fleet_manager') {
    return (
      <AppLayout
        title="Admin Operations Dashboard"
        subtitle="Role-based access control"
      >
        <div className="card stack-md">
          <h2 style={{ margin: 0, color: 'var(--navy-900)' }}>
            Admin Role Required
          </h2>
          <p style={{ margin: 0, color: 'var(--slate-600)' }}>
            Your current live Supabase account ({user?.email}) has role{' '}
            <strong>{user?.role}</strong>. Fleet mutations and deposit review
            endpoints enforce admin role permissions via FastAPI and PostgreSQL
            RLS.
          </p>
          <Link
            to="/dashboard"
            className="btn btn-primary"
            style={{ width: 'fit-content' }}
          >
            Return to Customer Dashboard
          </Link>
        </div>
      </AppLayout>
    )
  }

  return (
    <AppLayout
      title="Admin Operations Dashboard"
      subtitle="Monitor fleet availability, self-service inspections, and return settlements."
    >
      <div className="stack-lg">
        {adminError && <div className="alert-error">{adminError}</div>}

        <section className="grid-4">
          <StatCard
            label="Total Fleet"
            value={vehicles.length}
            hint={`${vehicles.filter((v) => v.status === 'Available').length} available now`}
            icon={CarFront}
          />
          <StatCard
            label="Active Trips"
            value={activeTrips}
            hint="Checked out via digital key"
            icon={ClipboardList}
          />
          <StatCard
            label="Flagged Returns"
            value={flaggedReturns}
            hint="Requires damage verification"
            icon={AlertTriangle}
          />
          <StatCard
            label="Settled Revenue"
            value={formatINR(totalRevenue)}
            hint={`${completedCount} completed · ${reservedCount} reserved · ${cancelledCount} cancelled`}
            icon={IndianRupee}
          />
        </section>

        <section className="card stack-md">
          <div className="row-between" style={{ gap: 10, flexWrap: 'wrap' }}>
            <div>
              <h2 style={{ margin: 0, fontSize: 18, color: 'var(--navy-900)' }}>
                Fleet Status &amp; Inventory Management
              </h2>
              <span style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                Add, edit, configure Indian INR category tariffs, or update vehicle availability
              </span>
            </div>
            <div className="row-gap" style={{ flexWrap: 'wrap' }}>
              {legacyPriceCount > 0 && (
                <button
                  type="button"
                  className="btn btn-navy btn-sm"
                  disabled={syncingPricing}
                  onClick={handleSyncInrPricing}
                >
                  <RefreshCw size={14} />{' '}
                  {syncingPricing
                    ? 'Syncing INR...'
                    : `Sync ${legacyPriceCount} Low Rate(s) to INR`}
                </button>
              )}
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setShowPricingConfig((prev) => !prev)}
              >
                <IndianRupee size={14} /> {showPricingConfig ? 'Close Rates' : 'Category INR Rates'}
              </button>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => setShowAddForm((prev) => !prev)}
              >
                <Plus size={15} /> {showAddForm ? 'Close Form' : 'Add Vehicle'}
              </button>
            </div>
          </div>

          {showPricingConfig && (
            <form
              onSubmit={handleSaveCategoryRate}
              className="card stack-md"
              style={{ background: 'var(--slate-50)' }}
            >
              <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                <strong style={{ color: 'var(--navy-900)' }}>
                  Configure Category INR Daily Rate &amp; Security Deposit
                </strong>
                <span style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                  Updates database pricing rules without changing vehicle availability
                </span>
              </div>
              <div className="grid-4">
                <div className="field">
                  <label htmlFor="cfg-category">Vehicle Category</label>
                  <select
                    id="cfg-category"
                    className="select"
                    value={categoryRateForm.category}
                    onChange={(e) =>
                      setCategoryRateForm({ ...categoryRateForm, category: e.target.value })
                    }
                  >
                    {categoryOptions.map((cat) => (
                      <option key={cat} value={cat}>
                        {cat}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="cfg-rate">Daily Rate (INR ₹)</label>
                  <input
                    id="cfg-rate"
                    type="number"
                    min={500}
                    className="input tabular"
                    value={categoryRateForm.dailyRate}
                    onChange={(e) =>
                      setCategoryRateForm({ ...categoryRateForm, dailyRate: e.target.value })
                    }
                  />
                </div>
                <div className="field">
                  <label htmlFor="cfg-deposit">Security Deposit (INR ₹)</label>
                  <input
                    id="cfg-deposit"
                    type="number"
                    min={1000}
                    className="input tabular"
                    value={categoryRateForm.depositAmount}
                    onChange={(e) =>
                      setCategoryRateForm({ ...categoryRateForm, depositAmount: e.target.value })
                    }
                  />
                </div>
                <div className="field" style={{ justifyContent: 'flex-end' }}>
                  <button type="submit" className="btn btn-navy btn-sm">
                    Save &amp; Apply INR Tariff
                  </button>
                </div>
              </div>
            </form>
          )}

          {showAddForm && (
            <form
              onSubmit={handleCreateVehicle}
              className="card stack-md"
              style={{ background: 'var(--slate-50)' }}
            >
              <div className="grid-4">
                <div className="field">
                  <label htmlFor="veh-name">Model Name</label>
                  <input
                    id="veh-name"
                    className="input"
                    value={newVehicle.name}
                    onChange={(e) =>
                      setNewVehicle({ ...newVehicle, name: e.target.value })
                    }
                    placeholder="Audi A4 Quattro"
                  />
                </div>
                <div className="field">
                  <label htmlFor="veh-plate">License Plate</label>
                  <input
                    id="veh-plate"
                    className="input"
                    value={newVehicle.plate}
                    onChange={(e) =>
                      setNewVehicle({ ...newVehicle, plate: e.target.value })
                    }
                    placeholder="AUD-9012"
                  />
                </div>
                <div className="field">
                  <label htmlFor="veh-rate">Daily Rate (INR ₹)</label>
                  <input
                    id="veh-rate"
                    type="number"
                    min="500"
                    className="input"
                    value={newVehicle.daily_rate}
                    onChange={(e) =>
                      setNewVehicle({
                        ...newVehicle,
                        daily_rate: e.target.value,
                      })
                    }
                  />
                </div>
                <div className="field">
                  <label htmlFor="veh-hub">Pickup Hub</label>
                  <select
                    id="veh-hub"
                    className="select"
                    value={newVehicle.hub}
                    onChange={(e) =>
                      setNewVehicle({ ...newVehicle, hub: e.target.value })
                    }
                  >
                    {RENTAL_HUBS.map((hub) => (
                      <option key={hub} value={hub}>
                        {hub}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="grid-3">
                <div className="field">
                  <label htmlFor="veh-cat">Category</label>
                  <input
                    id="veh-cat"
                    className="input"
                    value={newVehicle.category}
                    onChange={(e) =>
                      setNewVehicle({ ...newVehicle, category: e.target.value })
                    }
                    placeholder="Hatchback / Sedan / SUV / Electric SUV"
                  />
                </div>
                <div className="field">
                  <label htmlFor="veh-fuel">Fuel Type</label>
                  <select
                    id="veh-fuel"
                    className="select"
                    value={newVehicle.fuel_type}
                    onChange={(e) =>
                      setNewVehicle({ ...newVehicle, fuel_type: e.target.value })
                    }
                  >
                    <option value="Petrol">Petrol</option>
                    <option value="Diesel">Diesel</option>
                    <option value="Electric">Electric</option>
                    <option value="Hybrid">Hybrid</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="veh-image">Studio Image Preset</label>
                  <select
                    id="veh-image"
                    className="select"
                    value={newVehicle.image_url}
                    onChange={(e) =>
                      setNewVehicle({ ...newVehicle, image_url: e.target.value })
                    }
                  >
                    {VEHICLE_IMAGE_PRESETS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="row-between">
                <span style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                  Saved directly to Supabase `vehicles` and invalidates cache.
                </span>
                <button type="submit" className="btn btn-navy btn-sm">
                  Save Vehicle
                </button>
              </div>
            </form>
          )}

          {editingVehicle && (
            <form
              onSubmit={handleSaveEdit}
              className="card stack-md"
              style={{ background: 'var(--blue-50)', borderColor: 'var(--blue-100)' }}
            >
              <div className="row-between">
                <strong style={{ color: 'var(--navy-900)' }}>
                  Editing {editingVehicle.name} ({editingVehicle.plate})
                </strong>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => setEditingVehicle(null)}
                >
                  Cancel
                </button>
              </div>
              <div className="grid-4">
                <div className="field">
                  <label htmlFor="edit-name">Name</label>
                  <input
                    id="edit-name"
                    className="input"
                    value={editingVehicle.name}
                    onChange={(e) =>
                      setEditingVehicle({ ...editingVehicle, name: e.target.value })
                    }
                  />
                </div>
                <div className="field">
                  <label htmlFor="edit-category">Category</label>
                  <input
                    id="edit-category"
                    className="input"
                    value={editingVehicle.category}
                    onChange={(e) =>
                      setEditingVehicle({ ...editingVehicle, category: e.target.value })
                    }
                  />
                </div>
                <div className="field">
                  <label htmlFor="edit-rate">Daily Rate (INR ₹)</label>
                  <input
                    id="edit-rate"
                    type="number"
                    min="500"
                    className="input"
                    value={editingVehicle.dailyRate}
                    onChange={(e) =>
                      setEditingVehicle({ ...editingVehicle, dailyRate: e.target.value })
                    }
                  />
                </div>
                <div className="field">
                  <label htmlFor="edit-hub">Hub</label>
                  <input
                    id="edit-hub"
                    className="input"
                    value={editingVehicle.hub}
                    onChange={(e) =>
                      setEditingVehicle({ ...editingVehicle, hub: e.target.value })
                    }
                  />
                </div>
              </div>
              <div className="row-between">
                <span style={{ fontSize: 12, color: 'var(--slate-600)' }}>
                  Changes propagate immediately and invalidate vehicle caches.
                </span>
                <button type="submit" className="btn btn-primary btn-sm">
                  Save Changes
                </button>
              </div>
            </form>
          )}

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Vehicle</th>
                  <th>Plate</th>
                  <th>Hub</th>
                  <th>Rate</th>
                  <th>Odometer</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {vehicles.map((vehicle) => (
                  <tr key={vehicle.id}>
                    <td>
                      <div className="row-gap">
                        <img
                          src={vehicle.image}
                          alt={vehicle.name}
                          style={{
                            width: 52,
                            height: 34,
                            objectFit: 'cover',
                            borderRadius: 6,
                          }}
                        />
                        <div>
                          <div style={{ fontWeight: 700, color: 'var(--navy-900)' }}>
                            {vehicle.name}
                          </div>
                          <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                            {vehicle.category} · {vehicle.fuelType}
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="tabular">{vehicle.plate}</td>
                    <td>{vehicle.hub}</td>
                    <td className="tabular">{formatINR(vehicle.dailyRate)}/day</td>
                    <td className="tabular">
                      {vehicle.odometerKm.toLocaleString()} km
                    </td>
                    <td>
                      <StatusBadge status={vehicle.status} />
                    </td>
                    <td>
                      <div className="row-gap">
                        <select
                          className="select"
                          style={{ minWidth: 130, padding: '6px 10px' }}
                          value={vehicle.status}
                          onChange={(e) =>
                            handleStatusChange(vehicle.id, e.target.value)
                          }
                          aria-label={`Status for ${vehicle.name}`}
                        >
                          {VEHICLE_STATUSES.map((status) => (
                            <option key={status} value={status}>
                              {status}
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => setEditingVehicle({ ...vehicle })}
                        >
                          <Pencil size={13} /> Edit
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger-outline btn-sm"
                          onClick={() => setDeletingVehicle(vehicle)}
                          aria-label={`Delete ${vehicle.name}`}
                        >
                          <Trash2 size={13} /> Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        {reviewingBooking && (
          <section className="card stack-md" style={{ borderColor: 'var(--blue-500)' }}>
            <div className="row-between">
              <div>
                <h2 style={{ margin: 0, fontSize: 18, color: 'var(--navy-900)' }}>
                  Manual Photo Comparison &amp; Authorized Damage Review —{' '}
                  {reviewingBooking.bookingCode || reviewingBooking.id}
                </h2>
                <span style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                  OpenCV visual difference regions are flagged for verification. Inspect
                  pickup vs. return photos before authorizing any damage charge.
                </span>
              </div>
              <div className="row-gap">
                {reviewingBooking.pickupInspection && reviewingBooking.returnInspection && (
                  <Link
                    to={`/bookings/${reviewingBooking.id}/ai-comparison`}
                    className="btn btn-secondary btn-sm"
                  >
                    Open AI Visual Comparison
                  </Link>
                )}
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => setReviewingBooking(null)}
                >
                  Close Review
                </button>
              </div>
            </div>

            <div className="grid-4">
              {INSPECTION_SIDES.map((side) => {
                const pick = reviewingBooking.pickupInspection?.photos?.[side.key]
                const ret = reviewingBooking.returnInspection?.photos?.[side.key]
                return (
                  <div
                    key={side.key}
                    style={{
                      border: '1px solid var(--slate-200)',
                      borderRadius: 10,
                      padding: 8,
                    }}
                    className="stack-sm"
                  >
                    <div style={{ fontSize: 12, fontWeight: 700 }}>{side.label}</div>
                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 4 }}>
                      <img
                        src={pick?.preview || '/vehicles/sedan-silver.jpg'}
                        alt={`Pickup ${side.label}`}
                        style={{ width: '100%', aspectRatio: '4/3', objectFit: 'cover', borderRadius: 6 }}
                      />
                      <img
                        src={ret?.preview || '/vehicles/sedan-silver.jpg'}
                        alt={`Return ${side.label}`}
                        style={{ width: '100%', aspectRatio: '4/3', objectFit: 'cover', borderRadius: 6 }}
                      />
                    </div>
                  </div>
                )
              })}
            </div>

            <div className="row-between">
              <div className="field" style={{ maxWidth: 260 }}>
                <label htmlFor="auth-damage-charge">
                  Authorized Damage Charge (INR ₹)
                </label>
                <input
                  id="auth-damage-charge"
                  type="number"
                  min="0"
                  step="100"
                  className="input tabular"
                  value={authorizedDamage}
                  onChange={(e) => setAuthorizedDamage(e.target.value)}
                />
              </div>

              <div className="row-gap">
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() =>
                    handleReviewChange(
                      reviewingBooking.id,
                      'Resolved',
                      Number(authorizedDamage || 0),
                    )
                  }
                >
                  <CheckCircle2 size={14} /> Apply Charge &amp; Resolve
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() =>
                    handleReviewChange(reviewingBooking.id, 'Approved', 0)
                  }
                >
                  Approve (₹0 Charge · Release Deposit)
                </button>
              </div>
            </div>
          </section>
        )}

        <section className="card stack-md">
          <div className="row-between">
            <h2 style={{ margin: 0, fontSize: 18, color: 'var(--navy-900)' }}>
              Inspection &amp; Return Review Queue
            </h2>
            <span style={{ fontSize: 12, color: 'var(--slate-500)' }}>
              Compare pickup/return photos, apply authorized damage charges, or
              release deposits
            </span>
          </div>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Booking</th>
                  <th>Vehicle</th>
                  <th>Customer</th>
                  <th>Status</th>
                  <th>Damage</th>
                  <th>Settlement</th>
                  <th>Review Actions</th>
                </tr>
              </thead>
              <tbody>
                {bookings.map((booking) => {
                  const vehicle = vehicles.find(
                    (v) => v.id === booking.vehicleId,
                  )
                  const damageText = booking.returnInspection?.damageReported
                    ? booking.returnInspection.damageSeverity
                    : booking.pickupInspection?.damageReported
                      ? 'Pre-existing'
                      : 'None'

                  return (
                    <tr key={booking.id}>
                      <td className="tabular" style={{ fontWeight: 700 }}>
                        {booking.bookingCode || booking.id}
                      </td>
                      <td>{vehicle?.name || booking.vehicleId}</td>
                      <td>{booking.customerName}</td>
                      <td>
                        <StatusBadge status={booking.status} />
                      </td>
                      <td>
                        <StatusBadge
                          status={
                            damageText === 'None' ? 'Approved' : damageText
                          }
                        />
                      </td>
                      <td className="tabular">
                        {booking.receipt
                          ? formatINR(booking.receipt.totalAmount, { decimals: 2 })
                          : booking.estimatedTotal
                            ? `Est. ${formatINR(booking.estimatedTotal)}`
                            : 'Pending'}
                      </td>
                      <td>
                        {booking.receipt ? (
                          <div className="row-gap">
                            <button
                              type="button"
                              className="btn btn-navy btn-sm"
                              onClick={() => {
                                setReviewingBooking(booking)
                                setAuthorizedDamage(
                                  String(booking.receipt.damageAssessmentFee || 0),
                                )
                              }}
                            >
                              <Eye size={14} /> Compare &amp; Review
                            </button>
                            <Link
                              to={`/bookings/${booking.id}/ai-comparison`}
                              className="btn btn-secondary btn-sm"
                            >
                              AI Visual Diff
                            </Link>
                            <Link
                              to={`/bookings/${booking.id}/receipt`}
                              className="btn btn-secondary btn-sm"
                            >
                              <FileText size={14} /> Receipt
                            </Link>
                            <button
                              type="button"
                              className="btn btn-danger btn-sm"
                              onClick={() =>
                                handleReviewChange(booking.id, 'Flagged')
                              }
                            >
                              Flag
                            </button>
                          </div>
                        ) : booking.status === 'Reserved' ? (
                          <div className="row-gap">
                            <button
                              type="button"
                              className="btn btn-primary btn-sm"
                              onClick={() =>
                                handleBookingStatusChange(
                                  booking.id,
                                  'Active',
                                  'Approved by Fleet Admin',
                                )
                              }
                            >
                              Approve &amp; Activate
                            </button>
                            <button
                              type="button"
                              className="btn btn-danger btn-sm"
                              onClick={() =>
                                handleBookingStatusChange(
                                  booking.id,
                                  'Cancelled',
                                  'Cancelled by Fleet Admin',
                                )
                              }
                            >
                              Cancel
                            </button>
                            <Link
                              to={`/bookings/${booking.id}/pickup-inspection`}
                              className="btn btn-ghost btn-sm"
                            >
                              Pickup Flow
                            </Link>
                          </div>
                        ) : booking.status === 'Active' ? (
                          <div className="row-gap">
                            <Link
                              to={`/bookings/${booking.id}/return-inspection`}
                              className="btn btn-secondary btn-sm"
                            >
                              Return Flow
                            </Link>
                            <Link
                              to={`/bookings/${booking.id}`}
                              className="btn btn-ghost btn-sm"
                            >
                              Details
                            </Link>
                          </div>
                        ) : (
                          <Link
                            to={`/bookings/${booking.id}`}
                            className="btn btn-ghost btn-sm"
                          >
                            View Details
                          </Link>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </section>

        <section className="card stack-md">
          <div className="row-between" style={{ gap: 10, flexWrap: 'wrap' }}>
            <div className="row-gap">
              <CreditCard size={18} color="var(--blue-600)" />
              <div>
                <h2 style={{ margin: 0, fontSize: 18, color: 'var(--navy-900)' }}>
                  Booking Payments &amp; Desk Settlement
                </h2>
                <span style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                  Verify Pay at Pickup collections, track Demo UPI references (simulated), and manage refunds
                </span>
              </div>
            </div>
            <span className="badge badge-active">
              {payments.length || bookings.length} Payment Records
            </span>
          </div>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Booking</th>
                  <th>Customer</th>
                  <th>Method</th>
                  <th>Rental Payable (INR)</th>
                  <th>Deposit (Separate)</th>
                  <th>Transaction Ref</th>
                  <th>Status</th>
                  <th>Admin Action</th>
                </tr>
              </thead>
              <tbody>
                {(payments.length > 0
                  ? payments
                  : bookings.map((b) => ({
                      id: b.payment?.id || `pay-${b.id}`,
                      booking_id: b.id,
                      booking_code: b.bookingCode || b.id,
                      customer_name: b.customerName,
                      payment_method: b.paymentMethod || 'Pay at Pickup',
                      payment_status: b.paymentStatus || 'Pending',
                      amount: b.receipt?.totalAmount ?? b.estimatedTotal ?? 0,
                      security_deposit_amount: b.securityDepositAmount ?? 5000,
                      transaction_reference: b.transactionReference || 'Pending',
                    }))
                ).map((pay) => (
                  <tr key={pay.id || pay.booking_id}>
                    <td className="tabular" style={{ fontWeight: 700 }}>
                      {pay.booking_code || pay.booking_id}
                    </td>
                    <td>{pay.customer_name || 'Customer'}</td>
                    <td>{pay.payment_method}</td>
                    <td className="tabular">
                      {formatINR(pay.amount || 0, { decimals: 2 })}
                    </td>
                    <td className="tabular">
                      {formatINR(pay.security_deposit_amount || 5000)}
                    </td>
                    <td className="tabular" style={{ fontSize: 12 }}>
                      {pay.transaction_reference || 'Pending'}
                    </td>
                    <td>
                      <StatusBadge status={pay.payment_status} />
                    </td>
                    <td>
                      <div className="row-gap" style={{ flexWrap: 'wrap' }}>
                        {(pay.payment_status === 'Pending' || pay.payment_status === 'Failed') && (
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            onClick={() =>
                              handleAdminPaymentChange(pay.id, pay.booking_id, 'Successful')
                            }
                          >
                            Mark Paid
                          </button>
                        )}
                        {pay.payment_status === 'Successful' && (
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() =>
                              handleAdminPaymentChange(pay.id, pay.booking_id, 'Refunded')
                            }
                          >
                            Mark Refunded
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="card stack-md">
          <div className="row-between">
            <div className="row-gap">
              <Users size={18} color="var(--blue-600)" />
              <div>
                <h2 style={{ margin: 0, fontSize: 18, color: 'var(--navy-900)' }}>
                  Customer Directory &amp; Rental Analytics
                </h2>
                <span style={{ fontSize: 12, color: 'var(--slate-500)' }}>
                  Active renters, trip volume, and INR spend derived from live booking records
                </span>
              </div>
            </div>
            <span className="badge badge-active">
              {customerSummaries.length} Customers
            </span>
          </div>
          {customerSummaries.length === 0 ? (
            <div style={{ fontSize: 13, color: 'var(--slate-500)' }}>
              Customer activity will appear as bookings are created.
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Customer</th>
                    <th>Email</th>
                    <th>Bookings</th>
                    <th>Open Trips</th>
                    <th>Total Billed (INR)</th>
                  </tr>
                </thead>
                <tbody>
                  {customerSummaries.map((cust) => (
                    <tr key={cust.key}>
                      <td style={{ fontWeight: 700, color: 'var(--navy-900)' }}>{cust.name}</td>
                      <td>{cust.email}</td>
                      <td className="tabular">{cust.totalBookings}</td>
                      <td className="tabular">{cust.activeOrReserved}</td>
                      <td className="tabular">{formatINR(cust.totalSpend, { decimals: 2 })}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <AdminOperationsPanels />
      </div>

      {deletingVehicle && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="modal-dialog">
            <div className="modal-header">
              <h3>Confirm Vehicle Deletion</h3>
            </div>
            <div className="modal-body">
              <p style={{ margin: 0, fontSize: 14, color: 'var(--slate-700)' }}>
                Remove <strong>{deletingVehicle.name}</strong> ({deletingVehicle.plate}) from the
                fleet? Vehicles with active or upcoming reservations cannot be deleted and must
                be set to <strong>Maintenance</strong> or <strong>Unavailable</strong> instead.
              </p>
            </div>
            <div className="modal-footer">
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setDeletingVehicle(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-danger btn-sm"
                onClick={handleConfirmDeleteVehicle}
              >
                Delete Vehicle
              </button>
            </div>
          </div>
        </div>
      )}
    </AppLayout>
  )
}
