import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  DEMO_USERS,
  INITIAL_BOOKINGS,
  INITIAL_VEHICLES,
} from '../data/mockData'
import {
  adminUpdatePaymentStatusApi,
  cancelBookingApi,
  checkBackendHealth,
  checkSupabaseHealth,
  createBookingApi,
  createOrProcessPaymentApi,
  createVehicleApi,
  deleteVehicleApi,
  downloadReceiptApi,
  fetchAdminBffApi,
  fetchCustomerBffApi,
  fetchVehiclesApi,
  generateReceiptApi,
  loginUserApi,
  logoutUserApi,
  mapBookingFromApi,
  mapReceiptFromApi,
  mapVehicleFromApi,
  registerUserApi,
  submitPickupInspectionApi,
  submitReturnInspectionApi,
  syncInrPricingApi,
  updateBookingApi,
  updateBookingStatusApi,
  updatePricingConfigApi,
  updateReceiptReviewApi,
  updateVehicleApi,
  uploadInspectionPhotoApi,
} from '../services/api'
import { PRICING_CONFIG, computeBookingQuoteINR, resolveSecurityDepositINR } from '../utils/currency'
import { parseBookingISTTimestamp } from '../utils/datetime'
import { RentalContext } from './useRental'

const LIVE_SESSION_KEY = 'fleetpass_live_session_v1'
const DEMO_STORAGE_KEY = 'fleetpass_demo_sandbox_v1'

function readStorage(key) {
  try {
    const raw = localStorage.getItem(key)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

function writeStorage(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch {
    // Ignore storage quota errors
  }
}

function sanitizeCustomerError(err, fallback) {
  const msg = String(err?.message || '').trim()
  if (!msg) return fallback
  const technicalPattern =
    /supabase|postgres|pgrst|42501|23514|23p01|sql|fastapi|traceback|socket|econnrefused|failed to fetch/i
  if (technicalPattern.test(msg)) {
    return fallback
  }
  return msg
}

export function RentalProvider({ children }) {
  const initialSession = useMemo(() => readStorage(LIVE_SESSION_KEY), [])

  const [appMode, setAppMode] = useState(
    () => initialSession?.appMode || 'live',
  )
  const [accessToken, setAccessToken] = useState(
    () => initialSession?.accessToken || null,
  )
  const [user, setUser] = useState(() => initialSession?.user || null)

  const [vehicles, setVehicles] = useState([])
  const [bookings, setBookings] = useState([])
  const [payments, setPayments] = useState([])
  const [dataLoading, setDataLoading] = useState(false)
  const [dataError, setDataError] = useState('')

  const [pickupDrafts, setPickupDrafts] = useState({})
  const [returnDrafts, setReturnDrafts] = useState({})

  const [apiHealth, setApiHealth] = useState({
    status: 'checking',
    detail: 'Checking system status...',
    customerLabel: 'Checking service...',
  })
  const [toast, setToast] = useState(null)

  const showToast = useCallback((message, type = 'info') => {
    setToast((prev) => {
      if (prev && prev.message === message && Date.now() - prev.id < 2000) {
        return prev
      }
      return { id: Date.now(), message, type }
    })
  }, [])

  useEffect(() => {
    if (!toast) return undefined
    const timer = setTimeout(() => setToast(null), 3800)
    return () => clearTimeout(timer)
  }, [toast])

  useEffect(() => {
    writeStorage(LIVE_SESSION_KEY, { appMode, accessToken, user })
  }, [appMode, accessToken, user])

  const refreshApiHealth = useCallback(async () => {
    try {
      const data = await checkBackendHealth()
      let supabaseLabel = ''
      try {
        const sb = await checkSupabaseHealth()
        if (sb?.status === 'connected') supabaseLabel = ' · Supabase DB OK'
      } catch {
        supabaseLabel = ' · Supabase check failed'
      }
      setApiHealth({
        status: data?.status === 'healthy' ? 'healthy' : 'offline',
        detail: `FastAPI ${data?.status || 'connected'}${supabaseLabel}`,
        customerLabel: data?.status === 'healthy' ? 'Service Online' : 'Service Offline',
      })
    } catch {
      setApiHealth({
        status: 'offline',
        detail: 'FastAPI unreachable',
        customerLabel: 'Service Offline',
      })
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    checkBackendHealth()
      .then(async (data) => {
        if (cancelled) return
        let sbSuffix = ''
        try {
          const sb = await checkSupabaseHealth()
          if (sb?.status === 'connected') sbSuffix = ' · Supabase DB OK'
        } catch {
          sbSuffix = ' · Supabase check failed'
        }
        if (cancelled) return
        setApiHealth({
          status: data?.status === 'healthy' ? 'healthy' : 'offline',
          detail: `FastAPI ${data?.status || 'connected'}${sbSuffix}`,
          customerLabel: data?.status === 'healthy' ? 'Service Online' : 'Service Offline',
        })
      })
      .catch(() => {
        if (cancelled) return
        setApiHealth({
          status: 'offline',
          detail: 'FastAPI unreachable',
          customerLabel: 'Service Offline',
        })
      })
    return () => {
      cancelled = true
    }
  }, [])

  const syncFromBackend = useCallback(async (forceRefresh = false) => {
    const shouldRefresh = Boolean(forceRefresh)
    if (appMode === 'demo') {
      const demo = readStorage(DEMO_STORAGE_KEY)
      const nextVehicles = demo?.vehicles || INITIAL_VEHICLES
      const nextBookings = demo?.bookings || INITIAL_BOOKINGS
      setVehicles(nextVehicles)
      setBookings(nextBookings)
      setPayments(
        demo?.payments ||
          nextBookings.map((b) => ({
            id: `pay-${b.id}`,
            booking_id: b.id,
            booking_code: b.bookingCode || b.id,
            user_id: user?.id || DEMO_USERS.customer.id,
            vehicle_id: b.vehicleId,
            vehicle_name: nextVehicles.find((v) => v.id === b.vehicleId)?.name || b.vehicleId,
            customer_name: b.customerName,
            customer_email: b.customerEmail,
            payment_method: b.paymentMethod || 'Pay at Pickup',
            payment_status: b.paymentStatus || 'Pending',
            payment_mode: 'simulated',
            amount: Number(b.receipt?.totalAmount ?? b.estimatedTotal ?? 0),
            security_deposit_amount: Number(b.securityDepositAmount ?? PRICING_CONFIG.defaultDeposit),
            currency: 'INR',
            transaction_reference: b.transactionReference || `PAP-${b.id}`,
            notice: 'Demo Payment – No Real Money Transferred',
          })),
      )
      return
    }

    setDataLoading(true)
    setDataError('')
    try {
      if (accessToken && user) {
        try {
          const isOpsUser = user.role === 'admin' || user.role === 'fleet_manager'
          const payload = isOpsUser
            ? await fetchAdminBffApi(accessToken, { refresh: shouldRefresh })
            : await fetchCustomerBffApi(accessToken, { refresh: shouldRefresh })
          const mappedReceipts = {}
          for (const r of payload.receipts || []) {
            const mapped = mapReceiptFromApi(r)
            mappedReceipts[mapped.bookingId] = mapped
          }
          setVehicles((payload.vehicles || []).map(mapVehicleFromApi))
          setBookings(
            (payload.bookings || []).map((b) =>
              mapBookingFromApi(b, mappedReceipts),
            ),
          )
          setPayments(payload.payments || [])
        } catch (bffErr) {
          // Still load public vehicle catalog even if bookings/receipts RLS requires SQL alignment
          try {
            const vehRes = await fetchVehiclesApi({ refresh: shouldRefresh })
            setVehicles((vehRes.items || []).map(mapVehicleFromApi))
          } catch {
            // Keep existing vehicle error if backend itself is unreachable
          }
          throw bffErr
        }
      } else {
        const res = await fetchVehiclesApi({ refresh: shouldRefresh })
        setVehicles((res.items || []).map(mapVehicleFromApi))
        setBookings([])
        setPayments([])
      }
    } catch (err) {
      setDataError(
        user?.role === 'admin'
          ? err.message || 'Unable to load live telemetry.'
          : sanitizeCustomerError(err, 'Unable to refresh your rental data right now. Please try again.'),
      )
      if (err?.status === 401) {
        setAccessToken(null)
        setUser(null)
      }
    } finally {
      setDataLoading(false)
    }
  }, [appMode, accessToken, user])

  useEffect(() => {
    let cancelled = false
    Promise.resolve().then(() => {
      if (!cancelled) {
        void syncFromBackend()
      }
    })
    return () => {
      cancelled = true
    }
  }, [syncFromBackend])

  useEffect(() => {
    if (appMode === 'demo' && vehicles.length > 0) {
      writeStorage(DEMO_STORAGE_KEY, { vehicles, bookings, payments })
    }
  }, [appMode, vehicles, bookings, payments])

  // --- Auth Actions ---

  const login = useCallback(
    async ({ email, password }) => {
      const res = await loginUserApi({ email, password })
      const nextUser = {
        id: res.user.id,
        name: res.user.full_name,
        email: res.user.email,
        role: res.user.role,
        tier: res.user.tier,
      }
      setAppMode('live')
      setAccessToken(res.access_token)
      setUser(nextUser)
      showToast(`Signed in as ${nextUser.name}`)
      return nextUser
    },
    [showToast],
  )

  const register = useCallback(
    async ({ name, email, password }) => {
      const res = await registerUserApi({
        email,
        password,
        fullName: name,
      })
      if (res.email_confirmation_required || !res.access_token) {
        showToast(res.message)
        return { emailConfirmationRequired: true, message: res.message }
      }
      const nextUser = {
        id: res.user.id,
        name: res.user.full_name,
        email: res.user.email,
        role: res.user.role,
        tier: res.user.tier,
      }
      setAppMode('live')
      setAccessToken(res.access_token)
      setUser(nextUser)
      showToast(`Account created for ${nextUser.name}`)
      return nextUser
    },
    [showToast],
  )

  const enterDemoSandbox = useCallback(
    (role = 'customer') => {
      const demoUser = role === 'admin' ? DEMO_USERS.admin : DEMO_USERS.customer
      const existingDemo = readStorage(DEMO_STORAGE_KEY)
      setAppMode('demo')
      setAccessToken(null)
      setUser(demoUser)
      setVehicles(existingDemo?.vehicles || INITIAL_VEHICLES)
      setBookings(existingDemo?.bookings || INITIAL_BOOKINGS)
      setPayments(existingDemo?.payments || [])
      setDataError('')
      showToast(`Entered Offline Demo Sandbox as ${demoUser.name}`)
      return demoUser
    },
    [showToast],
  )

  const exitDemoSandbox = useCallback(() => {
    setAppMode('live')
    setAccessToken(null)
    setUser(null)
    setBookings([])
    showToast('Returned to Live API mode')
  }, [showToast])

  const logout = useCallback(async () => {
    if (appMode === 'live' && accessToken) {
      try {
        await logoutUserApi(accessToken)
      } catch {
        // Clear local session regardless
      }
    }
    setAccessToken(null)
    setUser(null)
    setBookings([])
    setPayments([])
    setPickupDrafts({})
    setReturnDrafts({})
    showToast('Signed out')
  }, [appMode, accessToken, showToast])

  // --- Booking & Inspection Workflows ---

  const createBooking = useCallback(
    async ({
      vehicleId,
      pickupDate,
      returnDate,
      pickupTime = '10:00',
      returnTime = '10:00',
      pickupLocation,
      returnLocation,
      paymentMethod = 'Pay at Pickup',
    }) => {
      if (appMode === 'demo') {
        const vehicle = vehicles.find((v) => v.id === vehicleId)
        if (!vehicle) return null
        const start = new Date(`${pickupDate}T${pickupTime}`)
        const end = new Date(`${returnDate}T${returnTime}`)
        const diffDays = Math.max(
          1,
          Math.ceil((end.getTime() - start.getTime()) / (1000 * 60 * 60 * 24)),
        )
        const quote = computeBookingQuoteINR({
          dailyRate: vehicle.dailyRate,
          days: diffDays,
          category: vehicle.category,
          explicitDeposit: vehicle.depositAmount,
        })
        const bookingId = `BK-2026-${Math.floor(1100 + Math.random() * 8800)}`
        const chosenPickup = pickupLocation || vehicle.hub
        const chosenReturn = returnLocation || chosenPickup
        const txRef = `PAP-${bookingId.slice(-4)}DEMO`
        const newBooking = {
          id: bookingId,
          bookingCode: bookingId,
          vehicleId: vehicle.id,
          customerName: user?.name || DEMO_USERS.customer.name,
          customerEmail: user?.email || DEMO_USERS.customer.email,
          pickupDate,
          returnDate,
          pickupTime,
          returnTime,
          days: quote.days,
          dailyRate: quote.dailyRate,
          subtotalAmount: quote.subtotalAmount,
          taxAmount: quote.taxAmount,
          estimatedTotal: quote.totalAmount,
          securityDepositAmount: quote.depositAmount,
          pickupHub: chosenPickup,
          pickupLocation: chosenPickup,
          returnLocation: chosenReturn,
          status: 'Reserved',
          lifecycleStage: 'Confirmed · Ready for Pickup',
          isUnlocked: false,
          canEdit: true,
          canCancel: true,
          editBlockedReason: null,
          pickupCode: `FP-${Math.floor(1000 + Math.random() * 8999)}`,
          paymentMethod,
          paymentStatus: 'Pending',
          transactionReference: txRef,
          pickupInspection: null,
          returnInspection: null,
          receipt: null,
        }
        setBookings((prev) => [newBooking, ...prev])
        setPayments((prev) => [
          {
            id: `pay-${bookingId}`,
            booking_id: bookingId,
            booking_code: bookingId,
            user_id: user?.id || DEMO_USERS.customer.id,
            vehicle_id: vehicle.id,
            vehicle_name: vehicle.name,
            customer_name: newBooking.customerName,
            customer_email: newBooking.customerEmail,
            payment_method: paymentMethod,
            payment_status: 'Pending',
            payment_mode: 'simulated',
            amount: quote.totalAmount,
            security_deposit_amount: quote.depositAmount,
            currency: 'INR',
            transaction_reference: txRef,
            notice: 'Demo Payment – No Real Money Transferred',
          },
          ...prev,
        ])
        setVehicles((prev) =>
          prev.map((v) =>
            v.id === vehicle.id ? { ...v, status: 'Booked' } : v,
          ),
        )
        showToast(`Demo booking ${bookingId} created`)
        return newBooking
      }

      const created = await createBookingApi(accessToken, {
        vehicleId,
        pickupDate,
        returnDate,
        pickupTime,
        returnTime,
        pickupLocation,
        returnLocation,
        paymentMethod,
      })
      const mapped = mapBookingFromApi(created)
      await syncFromBackend()
      showToast('Booking confirmed successfully.')
      return mapped
    },
    [appMode, accessToken, vehicles, user, syncFromBackend, showToast],
  )

  const hasBookingPickupStarted = useCallback(
    (booking) => {
      if (!booking) return false
      if (booking.hasPickupStarted || booking.pickupInspection) return true
      const draftPhotos = pickupDrafts[booking.id]?.photos
      return Boolean(
        draftPhotos &&
          Object.values(draftPhotos).some(
            (p) => p && (p.uploadStatus === 'uploaded' || p.preview || p.ref),
          ),
      )
    },
    [pickupDrafts],
  )

  const updateBooking = useCallback(
    async (
      bookingId,
      {
        pickupDate,
        returnDate,
        pickupTime,
        returnTime,
        pickupLocation,
        returnLocation,
      },
    ) => {
      if (appMode === 'demo') {
        const target = bookings.find((b) => b.id === bookingId)
        if (!target) throw new Error('Booking not found.')
        if (target.isUnlocked) {
          throw new Error(
            target.editBlockedReason ||
              'Booking cannot be edited after the vehicle has been unlocked.',
          )
        }
        if (hasBookingPickupStarted(target)) {
          throw new Error(
            'Booking cannot be edited once pickup inspection has started.',
          )
        }
        if (target.status !== 'Reserved') {
          throw new Error(`Only Reserved bookings can be edited (current: ${target.status}).`)
        }
        const vehicle = vehicles.find((v) => v.id === target.vehicleId)
        const pDate = pickupDate || target.pickupDate
        const rDate = returnDate || target.returnDate
        const pTime = pickupTime || target.pickupTime || '10:00'
        const rTime = returnTime || target.returnTime || '10:00'
        const startMs = parseBookingISTTimestamp(pDate, pTime)
        const endMs = parseBookingISTTimestamp(rDate, rTime)
        if (!Number.isFinite(startMs) || !Number.isFinite(endMs) || endMs <= startMs) {
          throw new Error('Return date and time must be after pickup date and time.')
        }
        const overlaps = bookings.some((other) => {
          if (other.id === target.id || other.vehicleId !== target.vehicleId) return false
          if (['Cancelled', 'Completed'].includes(other.status)) return false
          const oStart = parseBookingISTTimestamp(other.pickupDate, other.pickupTime || '10:00', other.pickupAt)
          const oEnd = parseBookingISTTimestamp(other.returnDate, other.returnTime || '10:00', other.returnAt)
          return startMs < oEnd && endMs > oStart
        })
        if (overlaps) {
          throw new Error('Selected dates overlap another reservation on this vehicle.')
        }
        const diffDays = Math.max(
          1,
          Math.ceil((endMs - startMs) / (1000 * 60 * 60 * 24)),
        )
        const quote = computeBookingQuoteINR({
          dailyRate: vehicle?.dailyRate ?? target.dailyRate,
          days: diffDays,
          category: vehicle?.category,
          explicitDeposit: vehicle?.depositAmount ?? target.securityDepositAmount,
        })
        const nextPickupLoc = (pickupLocation || target.pickupLocation || target.pickupHub || '').trim()
        const nextReturnLoc = (returnLocation || target.returnLocation || nextPickupLoc || '').trim()
        let updatedBooking = null
        setBookings((prev) =>
          prev.map((b) => {
            if (b.id !== bookingId) return b
            updatedBooking = {
              ...b,
              pickupDate: pDate,
              returnDate: rDate,
              pickupTime: pTime,
              returnTime: rTime,
              pickupAt: `${pDate}T${pTime.slice(0, 5)}:00+05:30`,
              returnAt: `${rDate}T${rTime.slice(0, 5)}:00+05:30`,
              days: quote.days,
              dailyRate: quote.dailyRate,
              subtotalAmount: quote.subtotalAmount,
              taxAmount: quote.taxAmount,
              estimatedTotal: quote.totalAmount,
              securityDepositAmount: quote.depositAmount,
              pickupHub: nextPickupLoc,
              pickupLocation: nextPickupLoc,
              returnLocation: nextReturnLoc,
              lockStatus: 'Locked',
            }
            return updatedBooking
          }),
        )
        showToast('Booking updated successfully.')
        return updatedBooking
      }

      const updated = await updateBookingApi(accessToken, bookingId, {
        pickupDate,
        returnDate,
        pickupTime,
        returnTime,
        pickupLocation,
        returnLocation,
      })
      const mapped = mapBookingFromApi(updated)
      setBookings((prev) => prev.map((b) => (b.id === mapped.id ? mapped : b)))
      await syncFromBackend()
      showToast('Booking changes saved.')
      return mapped
    },
    [appMode, accessToken, bookings, vehicles, hasBookingPickupStarted, syncFromBackend, showToast],
  )

  const cancelBooking = useCallback(
    async (bookingId, reason = null) => {
      if (appMode === 'demo') {
        const target = bookings.find((b) => b.id === bookingId)
        if (!target) throw new Error('Booking not found.')
        if (target.isUnlocked) {
          throw new Error(
            target.editBlockedReason ||
              'Booking cannot be cancelled after the vehicle has been unlocked.',
          )
        }
        if (hasBookingPickupStarted(target)) {
          throw new Error(
            'Booking cannot be cancelled once pickup inspection has started.',
          )
        }
        if (target.status !== 'Reserved') {
          throw new Error(`Only Reserved bookings can be cancelled (current: ${target.status}).`)
        }
        const cancelledAt = new Date().toISOString()
        const cancelReason = reason || 'Cancelled by customer prior to vehicle unlock'
        setBookings((prev) =>
          prev.map((b) =>
            b.id === bookingId
              ? {
                  ...b,
                  status: 'Cancelled',
                  lifecycleStage: 'Cancelled',
                  lockStatus: 'Access Denied',
                  canEdit: false,
                  canCancel: false,
                  cancelledAt,
                  cancellationReason: cancelReason,
                }
              : b,
          ),
        )
        const hasOtherOpen = bookings.some(
          (b) =>
            b.id !== bookingId &&
            b.vehicleId === target.vehicleId &&
            !['Cancelled', 'Completed'].includes(b.status),
        )
        if (!hasOtherOpen) {
          setVehicles((prev) =>
            prev.map((v) =>
              v.id === target.vehicleId && v.status === 'Booked'
                ? { ...v, status: 'Available' }
                : v,
            ),
          )
        }
        showToast(`Booking ${bookingId} cancelled`)
        return
      }
      const cancelled = await cancelBookingApi(accessToken, bookingId, reason)
      const mapped = mapBookingFromApi(cancelled)
      setBookings((prev) => prev.map((b) => (b.id === mapped.id ? mapped : b)))
      await syncFromBackend()
      showToast('Booking cancelled')
    },
    [appMode, accessToken, bookings, hasBookingPickupStarted, syncFromBackend, showToast],
  )

  const updateBookingStatus = useCallback(
    async (bookingId, status, reason = null) => {
      if (appMode === 'demo') {
        setBookings((prev) =>
          prev.map((b) => (b.id === bookingId ? { ...b, status } : b)),
        )
        showToast(`Booking ${bookingId} updated to ${status} (Demo)`)
        return
      }
      await updateBookingStatusApi(accessToken, bookingId, { status, reason })
      await syncFromBackend()
      showToast(`Booking updated to ${status}`)
    },
    [appMode, accessToken, syncFromBackend, showToast],
  )

  const savePickupDraft = useCallback(
    (bookingId, draft) => {
      const photosMap = draft?.photos || {}
      const started = Object.values(photosMap).some(
        (p) => p && (p.uploadStatus === 'uploaded' || p.preview || p.ref),
      )
      setPickupDrafts((prev) => ({
        ...prev,
        [bookingId]: { ...draft, updatedAt: new Date().toISOString() },
      }))
      if (appMode === 'demo') {
        setBookings((prev) =>
          prev.map((b) =>
            b.id === bookingId
              ? {
                  ...b,
                  hasPickupStarted: started || Boolean(b.pickupInspection),
                  canEdit:
                    b.status === 'Reserved' &&
                    !b.isUnlocked &&
                    !(started || Boolean(b.pickupInspection)),
                  canCancel:
                    b.status === 'Reserved' &&
                    !b.isUnlocked &&
                    !(started || Boolean(b.pickupInspection)),
                }
              : b,
          ),
        )
      }
    },
    [appMode],
  )

  const confirmPickup = useCallback(
    async (bookingId, { odometerKm, fuelLevel }) => {
      const draft = pickupDrafts[bookingId]
      const targetBooking = bookings.find((b) => b.id === bookingId)
      if (!targetBooking || !draft) return null

      if (appMode === 'demo') {
        const inspectionRecord = {
          submittedAt: new Date().toISOString(),
          odometerKm: Number(odometerKm),
          fuelLevel: Number(fuelLevel),
          notes:
            draft.notes || 'Self-service 4-side pickup inspection completed.',
          damageReported: Boolean(draft.damageReported),
          photos: draft.photos,
        }
        setBookings((prev) =>
          prev.map((b) =>
            b.id === bookingId
              ? { ...b, status: 'Active', pickupInspection: inspectionRecord }
              : b,
          ),
        )
        setVehicles((prev) =>
          prev.map((v) =>
            v.id === targetBooking.vehicleId
              ? {
                  ...v,
                  status: 'Active',
                  odometerKm: Number(odometerKm),
                  fuelLevel: Number(fuelLevel),
                }
              : v,
          ),
        )
        showToast(`Demo pickup confirmed for ${bookingId}`)
        return inspectionRecord
      }

      // Live Mode: upload any File objects to Supabase Storage (`inspection-photos`)
      const photoRefs = {}
      for (const side of ['front', 'rear', 'left', 'right']) {
        const item = draft.photos?.[side]
        if (!item) throw new Error(`Missing ${side} photo`)
        if (item.ref?.path) {
          photoRefs[side] = item.ref
        } else if (item.file) {
          photoRefs[side] = await uploadInspectionPhotoApi(
            accessToken,
            bookingId,
            { stage: 'pickup', side, file: item.file },
          )
        } else {
          throw new Error(`Please upload an image file for ${side} side.`)
        }
      }

      const result = await submitPickupInspectionApi(accessToken, bookingId, {
        odometer_km: Number(odometerKm),
        fuel_level: Number(fuelLevel),
        notes: draft.notes || '',
        damage_reported: Boolean(draft.damageReported),
        photos: photoRefs,
      })

      await syncFromBackend()
      showToast('Vehicle inspection completed.')
      return result
    },
    [appMode, accessToken, bookings, pickupDrafts, syncFromBackend, showToast],
  )

  const saveReturnDraft = useCallback((bookingId, draft) => {
    setReturnDrafts((prev) => ({
      ...prev,
      [bookingId]: { ...draft, updatedAt: new Date().toISOString() },
    }))
  }, [])

  const finalizeReturn = useCallback(
    async (bookingId, { odometerKm, fuelLevel }) => {
      const booking = bookings.find((b) => b.id === bookingId)
      const draft = returnDrafts[bookingId]
      if (!booking || !draft) return null

      if (appMode === 'demo') {
        const pickupOdo = booking.pickupInspection?.odometerKm ?? 0
        const pickupFuel = booking.pickupInspection?.fuelLevel ?? 100
        const returnOdo = Number(odometerKm)
        const returnFuel = Number(fuelLevel)
        const distanceDrivenKm = Math.max(0, returnOdo - pickupOdo)
        const includedKm = booking.days * PRICING_CONFIG.includedKmPerDay
        const extraKm = Math.max(0, distanceDrivenKm - includedKm)
        const extraMileageFee = Number((extraKm * PRICING_CONFIG.extraKmRate).toFixed(2))
        const fuelDropPct = Math.max(0, pickupFuel - returnFuel)
        const refuelFee =
          fuelDropPct > PRICING_CONFIG.fuelTolerancePct
            ? Number((fuelDropPct * PRICING_CONFIG.refuelRatePerPct).toFixed(2))
            : 0
        const baseRentalFee = booking.days * booking.dailyRate
        // Damage charges are only applied after authorized admin review
        const damageAssessmentFee = 0
        const serviceFee = PRICING_CONFIG.platformServiceFee
        const taxAmount = Number((booking.taxAmount ?? baseRentalFee * PRICING_CONFIG.gstRate).toFixed(2))
        const totalAmount = Number(
          (
            baseRentalFee +
            extraMileageFee +
            refuelFee +
            damageAssessmentFee +
            serviceFee +
            taxAmount
          ).toFixed(2),
        )

        const returnRecord = {
          submittedAt: new Date().toISOString(),
          odometerKm: returnOdo,
          fuelLevel: returnFuel,
          notes:
            draft.notes || 'Self-service 4-side return inspection completed.',
          damageReported: Boolean(draft.damageReported),
          damageSeverity: draft.damageReported
            ? draft.damageSeverity || 'Minor'
            : 'None',
          photos: draft.photos,
        }
        const receipt = {
          id: `rcp-${booking.id}`,
          receiptNumber: `RCP-${booking.id.replace('BK-', '')}`,
          issuedAt: new Date().toISOString(),
          baseRentalFee,
          distanceDrivenKm,
          includedKm,
          extraMileageFee,
          fuelDifferencePct: fuelDropPct,
          refuelFee,
          damageAssessmentFee,
          serviceFee,
          taxAmount,
          securityDepositAmount:
            booking.securityDepositAmount ?? PRICING_CONFIG.defaultDeposit,
          securityDepositStatus: draft.damageReported
            ? 'Hold Pending Review'
            : 'Pending Release',
          totalAmount,
          paymentStatus: 'Pending Settlement',
          reviewStatus: draft.damageReported ? 'Flagged' : 'Pending Review',
        }

        setBookings((prev) =>
          prev.map((b) =>
            b.id === bookingId
              ? {
                  ...b,
                  status: 'Completed',
                  returnInspection: returnRecord,
                  receipt,
                }
              : b,
          ),
        )
        setVehicles((prev) =>
          prev.map((v) =>
            v.id === booking.vehicleId
              ? {
                  ...v,
                  status: draft.damageReported ? 'Maintenance' : 'Available',
                  odometerKm: returnOdo,
                  fuelLevel: returnFuel,
                }
              : v,
          ),
        )
        showToast(`Demo return finalized · Receipt ${receipt.receiptNumber}`)
        return { returnRecord, receipt }
      }

      // Live Mode: upload return photos -> submit return inspection -> generate receipt
      // Guard against duplicate submission if return inspection already completed on server
      if (!(booking.status === 'Completed' && booking.returnInspection)) {
        const photoRefs = {}
        for (const side of ['front', 'rear', 'left', 'right']) {
          const item = draft.photos?.[side]
          if (!item) throw new Error(`Please upload a photo for the ${side} side.`)
          if (item.ref?.path) {
            photoRefs[side] = item.ref
          } else if (item.file) {
            photoRefs[side] = await uploadInspectionPhotoApi(
              accessToken,
              bookingId,
              { stage: 'return', side, file: item.file },
            )
          } else {
            throw new Error(`Please upload an image file for the ${side} side.`)
          }
        }

        await submitReturnInspectionApi(accessToken, bookingId, {
          odometer_km: Number(odometerKm),
          fuel_level: Number(fuelLevel),
          notes: draft.notes || '',
          damage_reported: Boolean(draft.damageReported),
          damage_severity: draft.damageReported
            ? draft.damageSeverity || 'Minor'
            : 'None',
          photos: photoRefs,
        })
      }

      try {
        const receipt = await generateReceiptApi(accessToken, bookingId)
        showToast('Your return inspection has been submitted.')
        return { receipt: mapReceiptFromApi(receipt) }
      } finally {
        await syncFromBackend()
      }
    },
    [appMode, accessToken, bookings, returnDrafts, syncFromBackend, showToast],
  )

  const downloadReceiptFile = useCallback(
    async (booking, format = 'json') => {
      if (appMode === 'demo' || !accessToken) {
        const payload = {
          receiptNumber: booking.receipt?.receiptNumber,
          bookingId: booking.bookingCode || booking.id,
          charges: booking.receipt,
        }
        const blob = new Blob([JSON.stringify(payload, null, 2)], {
          type: 'application/json',
        })
        const url = URL.createObjectURL(blob)
        const a = document.createElement('a')
        a.href = url
        a.download = `${booking.receipt?.receiptNumber || 'receipt'}.json`
        a.click()
        URL.revokeObjectURL(url)
        return
      }

      const blob = await downloadReceiptApi(accessToken, booking.id, format)
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `${booking.receipt?.receiptNumber || 'receipt'}.${format}`
      a.click()
      URL.revokeObjectURL(url)
    },
    [appMode, accessToken],
  )

  // --- Admin Actions ---

  const updateVehicleStatus = useCallback(
    async (vehicleId, status) => {
      if (appMode === 'demo') {
        setVehicles((prev) =>
          prev.map((v) => (v.id === vehicleId ? { ...v, status } : v)),
        )
        showToast(`Demo vehicle status updated to ${status}`)
        return
      }
      await updateVehicleApi(accessToken, vehicleId, { status })
      await syncFromBackend()
      showToast(`Vehicle status updated to ${status}`)
    },
    [appMode, accessToken, syncFromBackend, showToast],
  )

  const createVehicle = useCallback(
    async (payload) => {
      if (appMode === 'demo') {
        const created = {
          id: `veh-${Date.now()}`,
          brand: payload.brand || '',
          model: payload.model || '',
          name: payload.name,
          year: Number(payload.year || 2025),
          category: payload.category,
          transmission: payload.transmission || 'Automatic',
          fuelType: payload.fuel_type,
          seats: Number(payload.seats || 5),
          dailyRate: Number(payload.daily_rate),
          depositAmount: resolveSecurityDepositINR(payload.category, payload.deposit_amount),
          hub: payload.hub,
          plate: payload.plate,
          odometerKm: Number(payload.odometer_km || 0),
          fuelLevel: Number(payload.fuel_level ?? 100),
          status: payload.status || 'Available',
          image: payload.image_url || '/vehicles/sedan-silver.jpg',
          powertrain: payload.powertrain || 'Standard Powertrain',
          efficiency: payload.efficiency || 'Verified',
          features: [],
          description: payload.description || '',
        }
        setVehicles((prev) => [created, ...prev])
        showToast(`Added ${created.name} (Demo)`)
        return created
      }
      const created = await createVehicleApi(accessToken, payload)
      await syncFromBackend()
      showToast(`Added ${created.name} to fleet`)
      return mapVehicleFromApi(created)
    },
    [appMode, accessToken, syncFromBackend, showToast],
  )

  const deleteVehicle = useCallback(
    async (vehicleId) => {
      if (appMode === 'demo') {
        const hasOpen = bookings.some(
          (b) =>
            b.vehicleId === vehicleId &&
            !['Cancelled', 'Completed'].includes(b.status),
        )
        if (hasOpen) {
          throw new Error(
            'Cannot delete vehicle with active or upcoming reservations. Change status to Maintenance instead.',
          )
        }
        setVehicles((prev) => prev.filter((v) => v.id !== vehicleId))
        showToast('Vehicle removed from fleet (Demo)')
        return
      }
      await deleteVehicleApi(accessToken, vehicleId)
      await syncFromBackend()
      showToast('Vehicle deleted from fleet')
    },
    [appMode, accessToken, bookings, syncFromBackend, showToast],
  )

  const editVehicle = useCallback(
    async (vehicleId, payload) => {
      if (appMode === 'demo') {
        setVehicles((prev) =>
          prev.map((v) =>
            v.id === vehicleId
              ? {
                  ...v,
                  name: payload.name ?? v.name,
                  category: payload.category ?? v.category,
                  fuelType: payload.fuel_type ?? v.fuelType,
                  transmission: payload.transmission ?? v.transmission,
                  seats: Number(payload.seats ?? v.seats),
                  dailyRate: Number(payload.daily_rate ?? v.dailyRate),
                  hub: payload.hub ?? v.hub,
                  status: payload.status ?? v.status,
                }
              : v,
          ),
        )
        showToast('Vehicle details updated (Demo)')
        return
      }
      await updateVehicleApi(accessToken, vehicleId, payload)
      await syncFromBackend()
      showToast('Vehicle details updated')
    },
    [appMode, accessToken, syncFromBackend, showToast],
  )

  const updateReceiptReview = useCallback(
    async (bookingId, reviewStatus, damageCharge = null) => {
      const target = bookings.find((b) => b.id === bookingId)
      if (!target?.receipt) return

      if (appMode === 'demo') {
        const appliedDamage =
          damageCharge !== null
            ? Number(damageCharge)
            : target.receipt.damageAssessmentFee || 0
        const updatedTotal = Number(
          (
            target.receipt.baseRentalFee +
            target.receipt.extraMileageFee +
            target.receipt.refuelFee +
            appliedDamage +
            target.receipt.serviceFee +
            (target.receipt.taxAmount || 0)
          ).toFixed(2),
        )
        const depositStatus =
          appliedDamage > 0
            ? 'Partially Retained'
            : reviewStatus === 'Flagged'
              ? 'Hold Pending Review'
              : 'Released'
        setBookings((prev) =>
          prev.map((b) =>
            b.id === bookingId && b.receipt
              ? {
                  ...b,
                  receipt: {
                    ...b.receipt,
                    reviewStatus,
                    damageAssessmentFee: appliedDamage,
                    totalAmount: updatedTotal,
                    securityDepositStatus: depositStatus,
                  },
                }
              : b,
          ),
        )
        showToast(`Inspection ${bookingId} marked ${reviewStatus} (Demo)`)
        return
      }

      await updateReceiptReviewApi(accessToken, target.receipt.id, {
        reviewStatus,
        damageCharge,
      })
      await syncFromBackend()
      showToast(`Receipt marked ${reviewStatus}`)
    },
    [appMode, accessToken, bookings, syncFromBackend, showToast],
  )

  const recordBookingUnlockEvent = useCallback((bookingId, entry) => {
    if (!bookingId || !entry) return
    const isSuccessUnlock =
      entry.lock_status === 'Unlocked' && entry.unlock_result === 'success'
    setBookings((prev) =>
      prev.map((b) => {
        if (b.id !== bookingId) return b
        const nextHistory = [entry, ...(b.unlockHistory || [])].slice(0, 25)
        if (isSuccessUnlock) {
          return {
            ...b,
            isUnlocked: true,
            lockStatus: 'Unlocked',
            canEdit: false,
            canCancel: false,
            unlockedAt: b.unlockedAt || entry.unlocked_at || new Date().toISOString(),
            unlockHistory: nextHistory,
            editBlockedReason:
              'Booking editing and cancellation are locked once the vehicle has been unlocked. Please contact FleetPass Support for assistance.',
          }
        }
        if (entry.lock_status === 'Access Denied' || entry.unlock_result === 'denied') {
          return {
            ...b,
            lockStatus: b.isUnlocked ? 'Unlocked' : 'Access Denied',
            denialReason: entry.failure_reason || b.denialReason || 'Access Denied',
            unlockHistory: nextHistory,
          }
        }
        return {
          ...b,
          unlockHistory: nextHistory,
        }
      }),
    )
  }, [])

  const markBookingUnlocked = useCallback((bookingId) => {
    const ts = new Date().toISOString()
    setBookings((prev) =>
      prev.map((b) =>
        b.id === bookingId
          ? {
              ...b,
              isUnlocked: true,
              lockStatus: 'Unlocked',
              canEdit: false,
              canCancel: false,
              unlockedAt: b.unlockedAt || ts,
              editBlockedReason:
                'Booking editing and cancellation are locked once the vehicle has been unlocked. Please contact FleetPass Support for assistance.',
            }
          : b,
      ),
    )
  }, [])

  const processBookingPayment = useCallback(
    async ({
      bookingId,
      paymentMethod = 'Pay at Pickup',
      upiId = '',
      simulateOutcome = 'success',
    }) => {
      if (appMode === 'demo') {
        const target = bookings.find((b) => b.id === bookingId || b.bookingCode === bookingId)
        if (!target) throw new Error('Booking not found.')
        if (target.paymentStatus === 'Successful') {
          throw new Error('Payment for this booking is already Successful. Duplicate payment blocked.')
        }
        if (target.paymentStatus === 'Refunded') {
          throw new Error('Refunded booking payment cannot be charged again.')
        }
        if (
          target.paymentStatus === 'Pending' &&
          target.paymentMethod === 'Pay at Pickup' &&
          paymentMethod === 'Pay at Pickup'
        ) {
          throw new Error('Pay at Pickup is already registered and Pending for this booking.')
        }
        const vehicle = vehicles.find((v) => v.id === target.vehicleId)
        const nextStatus =
          paymentMethod === 'Pay at Pickup'
            ? 'Pending'
            : simulateOutcome === 'failed'
              ? 'Failed'
              : 'Successful'
        const txRef =
          paymentMethod === 'Pay at Pickup'
            ? `PAP-${Math.floor(100000 + Math.random() * 899999)}`
            : nextStatus === 'Failed'
              ? `UPI-FAIL-${Math.floor(100000 + Math.random() * 899999)}`
              : `UPI-DEMO-${Math.floor(100000 + Math.random() * 899999)}`
        const amount = Number(target.receipt?.totalAmount ?? target.estimatedTotal ?? 0)
        const nowIso = new Date().toISOString()
        const record = {
          id: `pay-${target.id}`,
          booking_id: target.id,
          booking_code: target.bookingCode || target.id,
          user_id: user?.id || DEMO_USERS.customer.id,
          vehicle_id: target.vehicleId,
          vehicle_name: vehicle?.name || target.vehicleId,
          customer_name: target.customerName,
          customer_email: target.customerEmail,
          payment_method: paymentMethod,
          payment_status: nextStatus,
          payment_mode: 'simulated',
          amount,
          security_deposit_amount: Number(target.securityDepositAmount ?? PRICING_CONFIG.defaultDeposit),
          currency: 'INR',
          transaction_reference: txRef,
          upi_id: upiId || 'demo@fleetpass.upi',
          paid_at: nextStatus === 'Successful' ? nowIso : null,
          updated_at: nowIso,
          notice: 'Demo Payment – No Real Money Transferred',
        }
        setPayments((prev) => {
          const rest = prev.filter((p) => p.booking_id !== target.id)
          return [record, ...rest]
        })
        setBookings((prev) =>
          prev.map((b) =>
            b.id === target.id
              ? {
                  ...b,
                  paymentMethod,
                  paymentStatus: nextStatus,
                  transactionReference: txRef,
                  payment: record,
                  receipt: b.receipt
                    ? {
                        ...b.receipt,
                        paymentMethod,
                        paymentStatus: nextStatus,
                        transactionReference: txRef,
                      }
                    : null,
                }
              : b,
          ),
        )
        showToast(
          nextStatus === 'Successful'
            ? 'Demo UPI payment recorded (Simulated — No Real Money Transferred).'
            : nextStatus === 'Failed'
              ? 'Demo UPI payment simulated as Failed. You can retry or switch to Pay at Pickup.'
              : 'Pay at Pickup confirmed (Payment Pending until pickup).',
          nextStatus === 'Failed' ? 'error' : 'info',
        )
        return record
      }

      const saved = await createOrProcessPaymentApi(accessToken, {
        bookingId,
        paymentMethod,
        upiId,
        simulateOutcome,
      })
      await syncFromBackend()
      showToast(
        saved.payment_status === 'Successful'
          ? 'Demo UPI payment recorded (No Real Money Transferred).'
          : saved.payment_status === 'Failed'
            ? 'Demo UPI simulation failed. You can retry anytime.'
            : 'Pay at Pickup confirmed (Status: Pending).',
        saved.payment_status === 'Failed' ? 'error' : 'info',
      )
      return saved
    },
    [appMode, accessToken, bookings, vehicles, user, syncFromBackend, showToast],
  )

  const adminUpdatePaymentStatus = useCallback(
    async (paymentId, { bookingId = null, paymentStatus, notes = null }) => {
      if (appMode === 'demo') {
        const nowIso = new Date().toISOString()
        setPayments((prev) =>
          prev.map((p) =>
            p.id === paymentId || (bookingId && p.booking_id === bookingId)
              ? {
                  ...p,
                  payment_status: paymentStatus,
                  paid_at: paymentStatus === 'Successful' ? nowIso : p.paid_at,
                  notes: notes || p.notes,
                  updated_at: nowIso,
                }
              : p,
          ),
        )
        setBookings((prev) =>
          prev.map((b) =>
            b.id === bookingId
              ? {
                  ...b,
                  paymentStatus,
                  receipt: b.receipt ? { ...b.receipt, paymentStatus } : null,
                }
              : b,
          ),
        )
        showToast(`Payment status updated to ${paymentStatus}`)
        return
      }
      await adminUpdatePaymentStatusApi(accessToken, paymentId, { paymentStatus, notes })
      await syncFromBackend()
      showToast(`Payment status updated to ${paymentStatus}`)
    },
    [appMode, accessToken, syncFromBackend, showToast],
  )

  const syncLegacyInrPricing = useCallback(async () => {
    if (appMode === 'demo') {
      showToast('Demo fleet already uses calibrated Indian INR pricing.')
      return { updated_count: 0 }
    }
    const res = await syncInrPricingApi(accessToken)
    await syncFromBackend()
    showToast(res.message || `Synced ${res.updated_count} vehicle INR rate(s).`)
    return res
  }, [appMode, accessToken, syncFromBackend, showToast])

  const updateCategoryPricingRule = useCallback(
    async ({ category, dailyRate, depositAmount = null, applyToFleet = true }) => {
      if (appMode === 'demo') {
        if (applyToFleet) {
          setVehicles((prev) =>
            prev.map((v) =>
              v.category?.toLowerCase() === category.toLowerCase()
                ? {
                    ...v,
                    dailyRate: Number(dailyRate),
                    depositAmount:
                      depositAmount != null && depositAmount !== ''
                        ? Number(depositAmount)
                        : v.depositAmount,
                  }
                : v,
            ),
          )
        }
        showToast(`Updated ${category} rate to INR ${dailyRate}/day (Demo)`)
        return
      }
      const res = await updatePricingConfigApi(accessToken, {
        category,
        dailyRate,
        depositAmount,
        applyToFleet,
      })
      await syncFromBackend()
      showToast(`Updated ${category} category INR rate`)
      return res
    },
    [appMode, accessToken, syncFromBackend, showToast],
  )

  const resetDemoData = useCallback(() => {
    if (appMode !== 'demo') {
      syncFromBackend()
      showToast('Refreshed live data from FastAPI')
      return
    }
    localStorage.removeItem(DEMO_STORAGE_KEY)
    setVehicles(INITIAL_VEHICLES)
    setBookings(INITIAL_BOOKINGS)
    setPickupDrafts({})
    setReturnDrafts({})
    showToast('Demo sandbox data reset')
  }, [appMode, syncFromBackend, showToast])

  const value = {
    appMode,
    user,
    accessToken,
    vehicles,
    bookings,
    payments,
    dataLoading,
    dataError,
    pickupDrafts,
    returnDrafts,
    apiHealth,
    toast,
    refreshApiHealth,
    syncFromBackend,
    login,
    register,
    enterDemoSandbox,
    exitDemoSandbox,
    logout,
    createBooking,
    updateBooking,
    cancelBooking,
    updateBookingStatus,
    hasBookingPickupStarted,
    recordBookingUnlockEvent,
    processBookingPayment,
    adminUpdatePaymentStatus,
    syncLegacyInrPricing,
    updateCategoryPricingRule,
    savePickupDraft,
    confirmPickup,
    saveReturnDraft,
    finalizeReturn,
    downloadReceiptFile,
    updateVehicleStatus,
    editVehicle,
    createVehicle,
    deleteVehicle,
    updateReceiptReview,
    markBookingUnlocked,
    resetDemoData,
    showToast,
  }

  return (
    <RentalContext.Provider value={value}>{children}</RentalContext.Provider>
  )
}
