import { Bell, CreditCard, IdCard, User } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { AppLayout } from '../components/AppLayout'
import { StatusBadge } from '../components/StatusBadge'
import { useRental } from '../context/useRental'
import {
  fetchMyLicenceApi,
  fetchNotificationsApi,
  markNotificationReadApi,
} from '../services/api'
import { formatINR } from '../utils/currency'

export function ProfilePage() {
  const { user, bookings, accessToken, appMode } = useRental()
  const [licence, setLicence] = useState(null)
  const [notifications, setNotifications] = useState([])

  useEffect(() => {
    if (appMode !== 'live' || !accessToken) return
    fetchMyLicenceApi(accessToken).then(setLicence).catch(() => {})
    fetchNotificationsApi(accessToken)
      .then((res) => setNotifications(res.items || []))
      .catch(() => {})
  }, [appMode, accessToken])

  const receipts = bookings.filter((b) => Boolean(b.receipt))

  const handleMarkRead = async (id) => {
    if (!accessToken) return
    await markNotificationReadApi(accessToken, id).catch(() => {})
    setNotifications((prev) =>
      prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)),
    )
  }

  return (
    <AppLayout
      title="Profile, Notifications & Payment History"
      subtitle="Account details, driving licence verification, and deposit settlement log"
    >
      <div className="stack-lg">
        <div className="grid-2">
          <section className="card stack-sm">
            <div className="row-gap">
              <User size={18} color="var(--blue-600)" />
              <h3 style={{ margin: 0 }}>Account Identity</h3>
            </div>
            <div style={{ fontSize: 14 }}>
              <div>Name: <strong>{user?.name}</strong></div>
              <div>Email: <strong>{user?.email}</strong></div>
              <div>Role: <StatusBadge status={user?.role || 'customer'} /></div>
              <div>Tier: <strong>{user?.tier || 'FleetPass Member'}</strong></div>
            </div>
          </section>

          <section className="card stack-sm">
            <div className="row-between">
              <div className="row-gap">
                <IdCard size={18} color="var(--blue-600)" />
                <h3 style={{ margin: 0 }}>Driving Licence</h3>
              </div>
              <Link to="/licence" className="btn btn-secondary btn-sm">
                Manage Licence
              </Link>
            </div>
            {licence ? (
              <div style={{ fontSize: 14 }}>
                <div>Number: <strong>{licence.masked_number}</strong></div>
                <div>Expiry: <strong>{licence.expiry_date}</strong></div>
                <div>Status: <StatusBadge status={licence.verification_status} /></div>
              </div>
            ) : (
              <div style={{ fontSize: 13, color: 'var(--slate-600)' }}>
                No driving licence submitted yet. Verify before pickup unlock.
              </div>
            )}
          </section>
        </div>

        <section className="card stack-sm">
          <div className="row-gap">
            <Bell size={18} color="var(--blue-600)" />
            <h3 style={{ margin: 0 }}>Notifications Feed</h3>
          </div>
          {notifications.length === 0 ? (
            <div style={{ fontSize: 13, color: 'var(--slate-500)' }}>
              No alerts recorded in the current backend session.
            </div>
          ) : (
            <div className="stack-xs">
              {notifications.map((n) => (
                <div
                  key={n.id}
                  className="row-between"
                  style={{ padding: '8px 0', borderBottom: '1px solid var(--slate-100)', fontSize: 13 }}
                >
                  <div>
                    <strong>{n.title}</strong> — {n.message}
                  </div>
                  {!n.is_read && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => handleMarkRead(n.id)}
                    >
                      Mark Read
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="card stack-sm">
          <div className="row-gap">
            <CreditCard size={18} color="var(--blue-600)" />
            <h3 style={{ margin: 0 }}>Receipts &amp; Security Deposit History</h3>
          </div>
          {receipts.length === 0 ? (
            <div style={{ fontSize: 13, color: 'var(--slate-500)' }}>
              No completed return receipts yet.
            </div>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Receipt</th>
                    <th>Booking</th>
                    <th>Total</th>
                    <th>Deposit Status</th>
                    <th>Payment</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {receipts.map((b) => (
                    <tr key={b.id}>
                      <td>{b.receipt.receiptNumber}</td>
                      <td>{b.bookingCode}</td>
                      <td className="tabular">{formatINR(b.receipt.totalAmount, { decimals: 2 })}</td>
                      <td>{b.receipt.securityDepositStatus}</td>
                      <td><StatusBadge status={b.receipt.paymentStatus} /></td>
                      <td>
                        <Link to={`/bookings/${b.id}/receipt`} className="btn btn-secondary btn-sm">
                          Open Receipt
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </AppLayout>
  )
}
