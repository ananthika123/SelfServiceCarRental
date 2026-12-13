/**
 * Asia/Kolkata (IST) date/time formatting and pickup-window validation helpers.
 */

export const APP_TIMEZONE = 'Asia/Kolkata'

const istDateTimeFormatter = new Intl.DateTimeFormat('en-IN', {
  timeZone: APP_TIMEZONE,
  day: '2-digit',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hour12: true,
})

const istTimeFormatter = new Intl.DateTimeFormat('en-IN', {
  timeZone: APP_TIMEZONE,
  hour: '2-digit',
  minute: '2-digit',
  hour12: true,
})

export function formatIST(input, fallback = '—') {
  if (!input) return fallback
  const dt = input instanceof Date ? input : new Date(input)
  if (Number.isNaN(dt.getTime())) return String(input)
  return `${istDateTimeFormatter.format(dt)} IST`
}

export function formatISTTime(input, fallback = '—') {
  if (!input) return fallback
  const dt = input instanceof Date ? input : new Date(input)
  if (Number.isNaN(dt.getTime())) return String(input)
  return `${istTimeFormatter.format(dt)} IST`
}

export function parseBookingISTTimestamp(dateStr, timeStr = '10:00', isoFallback = null) {
  if (isoFallback) {
    const parsedIso = new Date(isoFallback)
    if (!Number.isNaN(parsedIso.getTime())) return parsedIso.getTime()
  }
  if (!dateStr) return Number.NaN
  const hhmm = String(timeStr || '10:00').slice(0, 5)
  const parsed = new Date(`${String(dateStr).slice(0, 10)}T${hhmm}:00+05:30`)
  return parsed.getTime()
}

export function evaluateBookingUnlockWindowIST(booking) {
  if (!booking) {
    return { ok: false, reason: 'Access Denied: no active booking found for this vehicle.' }
  }
  if (booking.status === 'Cancelled') {
    return { ok: false, reason: 'Access Denied: booking has been cancelled.' }
  }
  if (booking.status === 'Completed') {
    return { ok: false, reason: 'Access Denied: booking has already been completed.' }
  }
  if (!['Reserved', 'Confirmed', 'Ready for Pickup', 'Active'].includes(booking.status)) {
    return {
      ok: false,
      reason: `Access Denied: booking status "${booking.status}" does not allow unlock.`,
    }
  }
  const start = parseBookingISTTimestamp(booking.pickupDate, booking.pickupTime || '10:00', booking.pickupAt)
  const end = parseBookingISTTimestamp(booking.returnDate, booking.returnTime || '10:00', booking.returnAt)
  if (Number.isFinite(start) && Number.isFinite(end)) {
    const now = Date.now()
    const windowStart = start - 6 * 60 * 60 * 1000
    const windowEnd = end + 60 * 60 * 1000
    if (now < windowStart) {
      return {
        ok: false,
        reason: `Access Denied: outside permitted pickup time (unlock opens at ${formatIST(windowStart)}).`,
      }
    }
    if (now > windowEnd) {
      return {
        ok: false,
        reason: `Access Denied: rental window expired at ${formatIST(end)}.`,
      }
    }
  }
  return { ok: true, reason: '' }
}
