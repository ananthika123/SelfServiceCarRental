/**
 * Centralized Indian Rupee (INR) formatting and booking pricing helpers.
 * Mirrors backend/app/core/pricing.py so frontend estimates match server totals.
 */

export const PRICING_CONFIG = {
  currencyCode: 'INR',
  currencySymbol: '₹',
  gstRate: 0.18,
  includedKmPerDay: 200,
  extraKmRate: 12,
  fuelTolerancePct: 5,
  refuelRatePerPct: 45,
  platformServiceFee: 199,
  defaultDeposit: 5000,
}

const CATEGORY_DEPOSITS = {
  hatchback: 5000,
  compact: 5000,
  sedan: 5000,
  'executive sedan': 7500,
  'compact suv': 6000,
  suv: 7500,
  'midsize suv': 10000,
  'mid-size suv': 7500,
  'luxury suv': 15000,
  'electric suv': 8000,
  electric: 8000,
  ev: 8000,
  hybrid: 8000,
}

export function resolveSecurityDepositINR(category, explicitDeposit = null) {
  if (explicitDeposit !== null && explicitDeposit !== undefined && Number(explicitDeposit) > 0) {
    return Number(explicitDeposit)
  }
  const key = String(category || '').trim().toLowerCase()
  if (key && CATEGORY_DEPOSITS[key]) return CATEGORY_DEPOSITS[key]
  for (const [cat, amount] of Object.entries(CATEGORY_DEPOSITS)) {
    if (key.includes(cat)) return amount
  }
  return PRICING_CONFIG.defaultDeposit
}

const inrWholeFormatter = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  maximumFractionDigits: 0,
})

const inrPreciseFormatter = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

export function formatINR(amount, { decimals = null } = {}) {
  const value = Number(amount || 0)
  if (!Number.isFinite(value)) return '₹0'
  if (decimals === 2) return inrPreciseFormatter.format(value)
  if (decimals === 0) return inrWholeFormatter.format(Math.round(value))
  return Number.isInteger(value) ? inrWholeFormatter.format(value) : inrPreciseFormatter.format(value)
}

export function computeBookingQuoteINR({
  dailyRate,
  days,
  category = '',
  explicitDeposit = null,
}) {
  const safeDays = Math.max(1, Number(days || 1))
  const rate = Math.round(Number(dailyRate || 0) * 100) / 100
  const subtotal = Math.round(rate * safeDays * 100) / 100
  const tax = Math.round(subtotal * PRICING_CONFIG.gstRate * 100) / 100
  const total = Math.round((subtotal + tax) * 100) / 100
  const deposit = resolveSecurityDepositINR(category, explicitDeposit)
  return {
    days: safeDays,
    dailyRate: rate,
    subtotalAmount: subtotal,
    taxAmount: tax,
    totalAmount: total,
    depositAmount: deposit,
  }
}
