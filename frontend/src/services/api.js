/**
 * Real FastAPI REST & BFF client for FleetPass.
 * Preserves clear separation between Live API requests and offline Demo mode.
 */

import { PRICING_CONFIG, resolveSecurityDepositINR } from '../utils/currency'

function resolveDefaultApiBaseUrl() {
  if (typeof window !== 'undefined' && window.location?.hostname) {
    const host = window.location.hostname
    const proto = window.location.protocol === 'https:' ? 'https:' : 'http:'
    return `${proto}//${host}:8000`
  }
  return 'http://127.0.0.1:8000'
}

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || resolveDefaultApiBaseUrl()
).replace(/\/+$/, '')

const API_V1 = `${API_BASE_URL}/api/v1`

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function requestJson(url, { token = null, timeoutMs = 30000, ...options } = {}) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)

  const headers = {
    ...(options.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(options.headers || {}),
  }

  try {
    const response = await fetch(url, {
      ...options,
      headers,
      signal: options.signal || controller.signal,
    })

    if (!response.ok) {
      let detail = `HTTP ${response.status}`
      try {
        const errBody = await response.json()
        detail = errBody?.detail || errBody?.message || detail
      } catch {
        // Non-JSON error body
      }
      throw new ApiError(detail, response.status)
    }

    if (response.status === 204) return null
    return await response.json()
  } catch (err) {
    if (err instanceof ApiError) throw err
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new ApiError('Request timed out while contacting backend.', 504)
    }
    const rawMsg = err?.message || 'Network error contacting backend.'
    const detailMsg = /failed to fetch/i.test(rawMsg)
      ? `Failed to fetch (${url}). Hard-refresh the page and confirm FastAPI is reachable at ${API_BASE_URL}.`
      : rawMsg
    throw new ApiError(detailMsg, 0)
  } finally {
    clearTimeout(timer)
  }
}

// --- Data Mappers (FastAPI snake_case -> React camelCase UI model) ---

export function mapVehicleFromApi(v) {
  return {
    id: v.id,
    brand: v.brand || '',
    model: v.model || '',
    name: v.name,
    year: v.year,
    category: v.category,
    transmission: v.transmission,
    fuelType: v.fuel_type,
    seats: v.seats,
    dailyRate: Number(v.daily_rate),
    depositAmount: resolveSecurityDepositINR(v.category, v.deposit_amount),
    hub: v.hub,
    plate: v.plate,
    odometerKm: Number(v.odometer_km ?? 0),
    fuelLevel: Number(v.fuel_level ?? 100),
    status: v.status,
    image: v.image_url || '/vehicles/sedan-silver.jpg',
    powertrain: v.powertrain || 'Standard Powertrain',
    efficiency: v.efficiency || 'Telematics Verified',
    features: Array.isArray(v.features) ? v.features : [],
    description: v.description || '',
  }
}

function mapPhotosFromApi(photos) {
  if (!photos) return null
  const out = {}
  for (const [side, ref] of Object.entries(photos)) {
    out[side] = {
      name: ref.filename || `${side}.jpg`,
      preview: ref.signed_url || ref.path || '',
      ref,
    }
  }
  return out
}

export function mapReceiptFromApi(r) {
  if (!r) return null
  return {
    id: r.id,
    receiptNumber: r.receipt_number,
    bookingId: r.booking_id,
    bookingCode: r.booking_code || null,
    customerName: r.customer_name || null,
    customerEmail: r.customer_email || null,
    vehicleName: r.vehicle_name || null,
    vehiclePlate: r.vehicle_plate || null,
    pickupDate: r.pickup_date || null,
    returnDate: r.return_date || null,
    pickupLocation: r.pickup_location || null,
    returnLocation: r.return_location || null,
    rentalDays: Number(r.rental_days || 1),
    dailyRate: Number(r.daily_rate || 0),
    issuedAt: r.issued_at,
    baseRentalFee: Number(r.base_rental_fee),
    distanceDrivenKm: Number(r.distance_driven_km),
    includedKm: Number(r.included_km),
    extraMileageFee: Number(r.extra_mileage_fee),
    fuelDifferencePct: Number(r.fuel_difference_pct),
    refuelFee: Number(r.refuel_fee),
    damageAssessmentFee: Number(r.damage_assessment_fee),
    serviceFee: Number(r.service_fee ?? PRICING_CONFIG.platformServiceFee),
    subtotalAmount: Number(
      r.subtotal_amount ??
        Number(r.base_rental_fee || 0) +
          Number(r.extra_mileage_fee || 0) +
          Number(r.refuel_fee || 0) +
          Number(r.damage_assessment_fee || 0) +
          Number(r.service_fee ?? PRICING_CONFIG.platformServiceFee),
    ),
    taxAmount: Number(r.tax_amount ?? 0),
    securityDepositAmount: Number(r.security_deposit_amount ?? PRICING_CONFIG.defaultDeposit),
    securityDepositStatus: r.security_deposit_status || 'Pending Release',
    totalAmount: Number(r.total_amount),
    paymentMethod: r.payment_method || 'Pay at Pickup',
    paymentStatus: r.payment_status || 'Pending Settlement',
    transactionReference: r.transaction_reference || null,
    reviewStatus: r.review_status || 'Pending Review',
  }
}

export function mapBookingFromApi(b, receiptsByBookingId = {}) {
  const pickup = b.pickup_inspection
    ? {
        submittedAt: b.pickup_inspection.submitted_at,
        odometerKm: Number(b.pickup_inspection.odometer_km),
        fuelLevel: Number(b.pickup_inspection.fuel_level),
        notes: b.pickup_inspection.notes || '',
        damageReported: Boolean(b.pickup_inspection.damage_reported),
        photos: mapPhotosFromApi(b.pickup_inspection.photos),
      }
    : null

  const ret = b.return_inspection
    ? {
        submittedAt: b.return_inspection.submitted_at,
        odometerKm: Number(b.return_inspection.odometer_km),
        fuelLevel: Number(b.return_inspection.fuel_level),
        notes: b.return_inspection.notes || '',
        damageReported: Boolean(b.return_inspection.damage_reported),
        damageSeverity: b.return_inspection.damage_severity || 'None',
        photos: mapPhotosFromApi(b.return_inspection.photos),
      }
    : null

  const receipt = receiptsByBookingId[b.id] || null
  const hasPickupStarted = Boolean(b.has_pickup_started || pickup)
  const isUnlocked = Boolean(
    b.is_unlocked || b.unlocked_at || b.status === 'Unlocked',
  )
  const canEdit =
    b.can_edit !== undefined
      ? Boolean(b.can_edit)
      : b.status === 'Reserved' && !isUnlocked && !hasPickupStarted
  const canCancel =
    b.can_cancel !== undefined
      ? Boolean(b.can_cancel)
      : b.status === 'Reserved' && !isUnlocked && !hasPickupStarted

  return {
    id: b.id,
    bookingCode: b.booking_code || b.id,
    vehicleId: b.vehicle_id,
    customerName: b.customer_name || 'Customer',
    customerEmail: b.customer_email || '',
    pickupDate: b.pickup_date,
    returnDate: b.return_date,
    pickupTime: b.pickup_time || '10:00',
    returnTime: b.return_time || '10:00',
    pickupAt: b.pickup_at || null,
    returnAt: b.return_at || null,
    days: Number(b.days),
    dailyRate: Number(b.daily_rate),
    subtotalAmount: Number(b.subtotal_amount ?? Number(b.days) * Number(b.daily_rate)),
    taxAmount: Number(b.tax_amount ?? 0),
    estimatedTotal: Number(b.estimated_total ?? Number(b.days) * Number(b.daily_rate)),
    securityDepositAmount: Number(b.security_deposit_amount ?? PRICING_CONFIG.defaultDeposit),
    pickupHub: b.pickup_location || b.pickup_hub,
    pickupLocation: b.pickup_location || b.pickup_hub,
    returnLocation: b.return_location || b.pickup_location || b.pickup_hub,
    status: b.status,
    lifecycleStage: b.lifecycle_stage || b.status,
    isUnlocked,
    hasPickupStarted,
    lockStatus: b.lock_status || (isUnlocked ? 'Unlocked' : 'Locked'),
    canEdit,
    canCancel,
    editBlockedReason: b.edit_blocked_reason || null,
    unlockedAt: b.unlocked_at || null,
    cancelledAt: b.cancelled_at || null,
    cancellationReason: b.cancellation_reason || null,
    pickupCode: b.pickup_code,
    paymentMethod: b.payment_method || 'Pay at Pickup',
    paymentStatus: b.payment_status || 'Pending',
    transactionReference: b.transaction_reference || null,
    payment: b.payment || null,
    pickupInspection: pickup,
    returnInspection: ret,
    receipt,
  }
}

// --- System & Health ---

export async function getApiOverview() {
  return requestJson(`${API_BASE_URL}/`, { timeoutMs: 3500 })
}

export async function checkBackendHealth() {
  return requestJson(`${API_BASE_URL}/health`, { timeoutMs: 3500 })
}

export async function checkSupabaseHealth() {
  return requestJson(`${API_BASE_URL}/health/supabase`, { timeoutMs: 5000 })
}

export async function getIntegrationsStatus() {
  return requestJson(`${API_BASE_URL}/health/integrations`, { timeoutMs: 3500 })
}

// --- Auth ---

export async function registerUserApi({ email, password, fullName }) {
  return requestJson(`${API_V1}/auth/register`, {
    method: 'POST',
    body: JSON.stringify({ email, password, full_name: fullName }),
  })
}

export async function loginUserApi({ email, password }) {
  return requestJson(`${API_V1}/auth/login`, {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  })
}

export async function logoutUserApi(token) {
  return requestJson(`${API_V1}/auth/logout`, {
    method: 'POST',
    token,
  })
}

export async function getCurrentUserApi(token) {
  return requestJson(`${API_V1}/auth/me`, { token })
}

// --- BFF Aggregations ---

export async function fetchCustomerBffApi(token, { refresh = false } = {}) {
  const qs = refresh ? '?refresh=true' : ''
  return requestJson(`${API_V1}/bff/customer-dashboard${qs}`, { token })
}

export async function fetchAdminBffApi(token, { refresh = false } = {}) {
  const qs = refresh ? '?refresh=true' : ''
  return requestJson(`${API_V1}/bff/admin-dashboard${qs}`, { token })
}

// --- Vehicles ---

export async function fetchVehiclesApi(params = {}) {
  const qs = new URLSearchParams()
  if (params.category && params.category !== 'All') qs.set('category', params.category)
  if (params.fuelType && params.fuelType !== 'All') qs.set('fuel_type', params.fuelType)
  if (params.status) qs.set('status', params.status)
  if (params.search) qs.set('search', params.search)
  if (params.refresh) qs.set('refresh', 'true')
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return requestJson(`${API_V1}/vehicles${suffix}`)
}

export async function createVehicleApi(token, payload) {
  return requestJson(`${API_V1}/vehicles`, {
    method: 'POST',
    token,
    body: JSON.stringify(payload),
  })
}

export async function updateVehicleApi(token, vehicleId, payload) {
  return requestJson(`${API_V1}/vehicles/${vehicleId}`, {
    method: 'PATCH',
    token,
    body: JSON.stringify(payload),
  })
}

export async function deleteVehicleApi(token, vehicleId) {
  return requestJson(`${API_V1}/vehicles/${vehicleId}`, {
    method: 'DELETE',
    token,
  })
}

// --- Bookings ---

export async function createBookingApi(
  token,
  {
    vehicleId,
    pickupDate,
    returnDate,
    pickupTime = '10:00',
    returnTime = '10:00',
    pickupLocation,
    returnLocation,
    paymentMethod = 'Pay at Pickup',
  },
) {
  return requestJson(`${API_V1}/bookings`, {
    method: 'POST',
    token,
    body: JSON.stringify({
      vehicle_id: vehicleId,
      pickup_date: pickupDate,
      return_date: returnDate,
      pickup_time: pickupTime,
      return_time: returnTime,
      pickup_location: pickupLocation,
      return_location: returnLocation,
      payment_method: paymentMethod,
    }),
  })
}

export async function updateBookingApi(
  token,
  bookingId,
  { pickupDate, returnDate, pickupTime, returnTime, pickupLocation, returnLocation },
) {
  return requestJson(`${API_V1}/bookings/${bookingId}`, {
    method: 'PATCH',
    token,
    body: JSON.stringify({
      ...(pickupDate ? { pickup_date: pickupDate } : {}),
      ...(returnDate ? { return_date: returnDate } : {}),
      ...(pickupTime ? { pickup_time: pickupTime } : {}),
      ...(returnTime ? { return_time: returnTime } : {}),
      ...(pickupLocation ? { pickup_location: pickupLocation } : {}),
      ...(returnLocation ? { return_location: returnLocation } : {}),
    }),
  })
}

export async function cancelBookingApi(token, bookingId, reason = null) {
  return requestJson(`${API_V1}/bookings/${bookingId}/cancel`, {
    method: 'POST',
    token,
    body: JSON.stringify(reason ? { reason } : {}),
  })
}

export async function updateBookingStatusApi(token, bookingId, { status, reason = null }) {
  return requestJson(`${API_V1}/bookings/${bookingId}/status`, {
    method: 'PATCH',
    token,
    body: JSON.stringify({
      status,
      ...(reason ? { reason } : {}),
    }),
  })
}

// --- Inspections & Storage Photo Upload ---

export async function fetchInspectionPhotosApi(token, bookingId, stage = 'pickup') {
  return requestJson(
    `${API_V1}/bookings/${bookingId}/inspections/photos?stage=${encodeURIComponent(stage)}`,
    { token },
  )
}

export async function deleteInspectionPhotoApi(token, bookingId, { stage = 'pickup', side }) {
  return requestJson(
    `${API_V1}/bookings/${bookingId}/inspections/photos/${encodeURIComponent(side)}?stage=${encodeURIComponent(stage)}`,
    {
      method: 'DELETE',
      token,
    },
  )
}

export async function uploadInspectionPhotoApi(token, bookingId, { stage, side, file }) {
  const formData = new FormData()
  formData.append('stage', stage)
  formData.append('side', side)
  formData.append('file', file)
  return requestJson(`${API_V1}/bookings/${bookingId}/inspections/photos`, {
    method: 'POST',
    token,
    body: formData,
    timeoutMs: 60000,
  })
}

export async function submitPickupInspectionApi(token, bookingId, payload) {
  return requestJson(`${API_V1}/bookings/${bookingId}/pickup-inspection`, {
    method: 'POST',
    token,
    body: JSON.stringify(payload),
    timeoutMs: 60000,
  })
}

export async function submitReturnInspectionApi(token, bookingId, payload) {
  return requestJson(`${API_V1}/bookings/${bookingId}/return-inspection`, {
    method: 'POST',
    token,
    body: JSON.stringify(payload),
    timeoutMs: 60000,
  })
}

// --- Receipts ---

export async function generateReceiptApi(token, bookingId) {
  return requestJson(`${API_V1}/bookings/${bookingId}/receipt`, {
    method: 'POST',
    token,
  })
}

export async function updateReceiptReviewApi(
  token,
  receiptId,
  { reviewStatus, damageCharge = null, securityDepositStatus = null },
) {
  return requestJson(`${API_V1}/receipts/${receiptId}/review`, {
    method: 'PATCH',
    token,
    body: JSON.stringify({
      review_status: reviewStatus,
      ...(damageCharge !== null ? { damage_charge: Number(damageCharge) } : {}),
      ...(securityDepositStatus
        ? { security_deposit_status: securityDepositStatus }
        : {}),
    }),
  })
}

export async function downloadReceiptApi(token, bookingId, format = 'json') {
  const response = await fetch(
    `${API_V1}/bookings/${bookingId}/receipt/download?format=${format}`,
    {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    },
  )
  if (!response.ok) {
    throw new ApiError(`Failed to download receipt (HTTP ${response.status})`, response.status)
  }
  return response.blob()
}

export async function initiateDepositReleaseApi(token, receiptId) {
  return requestJson(`${API_V1}/receipts/${receiptId}/initiate-deposit-release`, {
    method: 'POST',
    token,
  })
}

// --- Driving Licence Verification ---

export async function fetchMyLicenceApi(token) {
  return requestJson(`${API_V1}/licence/me`, { token })
}

export async function submitLicenceApi(token, payload) {
  return requestJson(`${API_V1}/licence/submit`, {
    method: 'POST',
    token,
    body: JSON.stringify(payload),
  })
}

export async function uploadLicenceImageApi(token, side, file) {
  const formData = new FormData()
  formData.append('side', side)
  formData.append('file', file)
  return requestJson(`${API_V1}/licence/upload-image`, {
    method: 'POST',
    token,
    body: formData,
    timeoutMs: 25000,
  })
}

export async function fetchAllLicencesApi(token) {
  return requestJson(`${API_V1}/licence/all`, { token })
}

export async function reviewLicenceApi(token, userId, payload) {
  return requestJson(`${API_V1}/licence/${userId}/review`, {
    method: 'PATCH',
    token,
    body: JSON.stringify(payload),
  })
}

// --- Parking Bays & Fleet Readiness ---

export async function fetchParkingBaysApi(hub = '') {
  const qs = hub ? `?hub=${encodeURIComponent(hub)}` : ''
  return requestJson(`${API_V1}/parking/bays${qs}`)
}

export async function createParkingBayApi(token, payload) {
  return requestJson(`${API_V1}/parking/bays`, {
    method: 'POST',
    token,
    body: JSON.stringify(payload),
  })
}

export async function updateVehicleReadinessApi(token, vehicleId, payload) {
  return requestJson(`${API_V1}/vehicles/${vehicleId}/readiness`, {
    method: 'POST',
    token,
    body: JSON.stringify(payload),
  })
}

// --- Digital Key & Simulated Smart-Lock ---

export async function fetchVehicleLockStatusApi(token, vehicleId, bookingId = '') {
  const qs = bookingId ? `?booking_id=${encodeURIComponent(bookingId)}` : ''
  return requestJson(`${API_BASE_URL}/api/vehicles/${vehicleId}/lock-status${qs}`, { token })
}

export async function unlockVehicleApi(
  token,
  vehicleId,
  { bookingId = '', simulateFailure = false } = {},
) {
  return requestJson(`${API_BASE_URL}/api/vehicles/${vehicleId}/unlock`, {
    method: 'POST',
    token,
    timeoutMs: 60000,
    body: JSON.stringify({
      booking_id: bookingId || null,
      simulate_failure: simulateFailure,
    }),
  })
}

export async function requestDigitalKeyApi(token, bookingId) {
  return requestJson(`${API_V1}/digital-keys/${bookingId}/request`, {
    method: 'POST',
    token,
    timeoutMs: 45000,
  })
}

export async function executeDigitalUnlockApi(token, bookingId, { unlockToken, simulateFailure = false }) {
  return requestJson(`${API_V1}/digital-keys/${bookingId}/unlock`, {
    method: 'POST',
    token,
    timeoutMs: 60000,
    body: JSON.stringify({ unlock_token: unlockToken, simulate_failure: simulateFailure }),
  })
}

export async function fetchDigitalKeyStatusApi(token, bookingId) {
  return requestJson(`${API_V1}/digital-keys/${bookingId}/status`, { token })
}

export async function fetchUnlockAuditLogsApi(token) {
  return requestJson(`${API_V1}/digital-keys/audit/logs`, { token })
}

// --- AI OpenCV Visual Comparison ---

export async function runAiAnalysisApi(token, bookingId) {
  return requestJson(`${API_V1}/ai-inspections/${bookingId}/analyze`, {
    method: 'POST',
    token,
    timeoutMs: 60000,
  })
}

export async function verifyReturnPhotoSideApi(token, bookingId, { side, file }) {
  const formData = new FormData()
  formData.append('side', side)
  formData.append('file', file)
  return requestJson(`${API_V1}/ai-inspections/${bookingId}/verify-side`, {
    method: 'POST',
    token,
    body: formData,
    timeoutMs: 30000,
  })
}

export async function fetchAiReportApi(token, bookingId) {
  return requestJson(`${API_V1}/ai-inspections/${bookingId}`, { token })
}

export async function submitAiDecisionApi(token, bookingId, payload) {
  return requestJson(`${API_V1}/ai-inspections/${bookingId}/decision`, {
    method: 'POST',
    token,
    body: JSON.stringify(payload),
  })
}

export async function fetchAiAuditLogsApi(token) {
  return requestJson(`${API_V1}/ai-inspections/audit/logs`, { token })
}

// --- Notifications & System Monitoring ---

export async function fetchNotificationsApi(token) {
  return requestJson(`${API_V1}/notifications`, { token })
}

export async function markNotificationReadApi(token, notificationId) {
  return requestJson(`${API_V1}/notifications/${notificationId}/read`, {
    method: 'POST',
    token,
  })
}

export async function fetchSystemMetricsApi() {
  return requestJson(`${API_BASE_URL}/metrics`)
}

export async function fetchIntegrationsHealthApi() {
  return requestJson(`${API_BASE_URL}/health/integrations`)
}

export async function fetchAdminEventsApi(token) {
  return requestJson(`${API_V1}/integrations/events`, { token })
}

// --- INR Pricing Configuration & Simple Hackathon Payments ---

export async function fetchPricingConfigApi(token) {
  return requestJson(`${API_V1}/vehicles/pricing-config`, { token })
}

export async function updatePricingConfigApi(
  token,
  { category, dailyRate, depositAmount = null, applyToFleet = true },
) {
  return requestJson(`${API_V1}/vehicles/pricing-config`, {
    method: 'PATCH',
    token,
    body: JSON.stringify({
      category,
      daily_rate: Number(dailyRate),
      ...(depositAmount != null && depositAmount !== ''
        ? { deposit_amount: Number(depositAmount) }
        : {}),
      apply_to_fleet: applyToFleet,
    }),
  })
}

export async function syncInrPricingApi(token) {
  return requestJson(`${API_V1}/vehicles/sync-inr-pricing`, {
    method: 'POST',
    token,
  })
}

export async function createOrProcessPaymentApi(
  token,
  { bookingId, paymentMethod = 'Pay at Pickup', upiId = null, simulateOutcome = 'success' },
) {
  return requestJson(`${API_V1}/payments`, {
    method: 'POST',
    token,
    body: JSON.stringify({
      booking_id: bookingId,
      payment_method: paymentMethod,
      ...(upiId ? { upi_id: upiId } : {}),
      simulate_outcome: simulateOutcome,
    }),
  })
}

export async function fetchPaymentsApi(token) {
  return requestJson(`${API_V1}/payments`, { token })
}

export async function fetchBookingPaymentApi(token, bookingId) {
  return requestJson(`${API_V1}/bookings/${bookingId}/payment`, { token })
}

export async function adminUpdatePaymentStatusApi(
  token,
  paymentId,
  { paymentStatus, notes = null },
) {
  return requestJson(`${API_V1}/payments/${paymentId}/status`, {
    method: 'PATCH',
    token,
    body: JSON.stringify({
      payment_status: paymentStatus,
      ...(notes ? { notes } : {}),
    }),
  })
}
