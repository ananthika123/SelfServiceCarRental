export function StatusBadge({ status }) {
  const normalized = String(status || '').toLowerCase()
  const variant =
    normalized === 'available' ||
    normalized === 'completed' ||
    normalized === 'approved' ||
    normalized === 'paid' ||
    normalized === 'successful' ||
    normalized === 'unlocked' ||
    normalized === 'success'
      ? 'badge-available'
      : normalized === 'active' ||
          normalized === 'booked' ||
          normalized === 'reserved' ||
          normalized === 'refunded' ||
          normalized === 'released' ||
          normalized === 'unlocking'
        ? 'badge-active'
        : normalized === 'maintenance' ||
            normalized === 'pending' ||
            normalized === 'pending settlement' ||
            normalized === 'pending release' ||
            normalized === 'locked' ||
            normalized === 'already_unlocked'
          ? 'badge-maintenance'
          : 'badge-flagged'

  return <span className={`badge ${variant}`}>{status}</span>
}
