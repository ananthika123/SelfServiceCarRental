import {
  Activity,
  CheckCircle2,
  Eye,
  IdCard,
  MapPin,
  RefreshCw,
  Wrench,
} from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useRental } from '../context/useRental'
import {
  fetchAdminEventsApi,
  fetchAiAuditLogsApi,
  fetchAllLicencesApi,
  fetchIntegrationsHealthApi,
  fetchParkingBaysApi,
  fetchSystemMetricsApi,
  fetchUnlockAuditLogsApi,
  reviewLicenceApi,
  updateVehicleReadinessApi,
} from '../services/api'
import { StatusBadge } from './StatusBadge'

export function AdminOperationsPanels() {
  const {
    appMode,
    user,
    accessToken,
    vehicles,
    showToast,
    syncFromBackend,
    updateVehicleStatus,
  } = useRental()

  const [bays, setBays] = useState([])
  const [licences, setLicences] = useState([])
  const [auditLogs, setAuditLogs] = useState([])
  const [unlockLogs, setUnlockLogs] = useState([])
  const [metrics, setMetrics] = useState(null)
  const [integrations, setIntegrations] = useState(null)
  const [eventsData, setEventsData] = useState(null)

  const canManageOps = user?.role === 'admin' || user?.role === 'fleet_manager'

  const loadOperationalData = useCallback(async () => {
    fetchParkingBaysApi().then(setBays).catch(() => {})
    fetchSystemMetricsApi().then(setMetrics).catch(() => {})
    fetchIntegrationsHealthApi().then(setIntegrations).catch(() => {})

    if (appMode === 'live' && accessToken && canManageOps) {
      fetchAllLicencesApi(accessToken).then(setLicences).catch(() => {})
      fetchAiAuditLogsApi(accessToken)
        .then((res) => setAuditLogs(res.items || []))
        .catch(() => {})
      fetchUnlockAuditLogsApi(accessToken)
        .then((res) => setUnlockLogs(res.items || []))
        .catch(() => {})
      if (user?.role === 'admin') {
        fetchAdminEventsApi(accessToken).then(setEventsData).catch(() => {})
      }
    }
  }, [appMode, accessToken, canManageOps, user?.role])

  useEffect(() => {
    let cancelled = false
    Promise.resolve().then(() => {
      if (!cancelled) {
        void loadOperationalData()
      }
    })
    return () => {
      cancelled = true
    }
  }, [loadOperationalData])

  const handleReadiness = async (vehicleId, decision) => {
    if (appMode !== 'live' || !accessToken) {
      updateVehicleStatus(vehicleId, decision === 'approve_ready' ? 'Available' : 'Maintenance')
      showToast(`Demo readiness updated (${decision})`)
      return
    }
    try {
      await updateVehicleReadinessApi(accessToken, vehicleId, {
        decision,
        reason:
          decision === 'approve_ready'
            ? 'Fleet Manager approved readiness'
            : 'Held in maintenance pending check',
      })
      showToast(`Vehicle readiness: ${decision}`)
      syncFromBackend()
      loadOperationalData()
    } catch (err) {
      showToast(err.message || 'Readiness update failed', 'error')
    }
  }

  const handleLicenceReview = async (userId, status) => {
    if (appMode !== 'live' || !accessToken) return
    try {
      await reviewLicenceApi(accessToken, userId, {
        verification_status: status,
        notes: `Reviewed by ${user?.name || 'Admin'}`,
      })
      showToast(`Licence marked ${status}`)
      loadOperationalData()
    } catch (err) {
      showToast(err.message || 'Licence review failed', 'error')
    }
  }

  return (
    <div className="stack-lg">
      {/* 1. Fleet Manager Readiness & Parking Bays */}
      <section className="card stack-md">
        <div className="row-between">
          <div>
            <h2 style={{ margin: 0, fontSize: 18, color: 'var(--navy-900)' }}>
              Fleet Readiness &amp; Parking Bay Control
            </h2>
            <p style={{ margin: '2px 0 0', fontSize: 13, color: 'var(--slate-500)' }}>
              Vehicles with damage stay blocked in Maintenance until cleared by Fleet Manager or Admin
            </p>
          </div>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={loadOperationalData}
          >
            <RefreshCw size={14} /> Refresh Telemetry
          </button>
        </div>

        <div className="grid-2">
          <div className="stack-xs">
            <strong style={{ fontSize: 13, color: 'var(--navy-900)' }}>
              Maintenance &amp; Readiness Approvals
            </strong>
            {vehicles.slice(0, 6).map((v) => (
              <div
                key={v.id}
                className="row-between"
                style={{ padding: '8px 0', borderBottom: '1px solid var(--slate-100)', fontSize: 13 }}
              >
                <div>
                  <strong>{v.name}</strong> ({v.plate}) · <StatusBadge status={v.status} />
                </div>
                <div className="row-gap">
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => handleReadiness(v.id, 'approve_ready')}
                  >
                    <CheckCircle2 size={13} /> Approve Ready
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => handleReadiness(v.id, 'mark_maintenance')}
                  >
                    <Wrench size={13} /> Hold
                  </button>
                </div>
              </div>
            ))}
          </div>

          <div className="stack-xs">
            <strong style={{ fontSize: 13, color: 'var(--navy-900)' }}>
              Assigned Parking Bays
            </strong>
            {bays.map((b) => (
              <div
                key={b.id}
                className="row-between"
                style={{ padding: '8px 0', borderBottom: '1px solid var(--slate-100)', fontSize: 13 }}
              >
                <div className="row-gap">
                  <MapPin size={14} color="var(--blue-600)" />
                  <span>
                    <strong>{b.bay_code}</strong> · {b.hub}{' '}
                    {b.ev_charger ? '(EV)' : ''}
                  </span>
                </div>
                <span style={{ color: 'var(--slate-600)' }}>
                  {b.vehicle_name || 'Available'}
                </span>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* 2. System Monitoring, Observability & Event Stream */}
      <section className="card stack-md">
        <div className="row-between">
          <div className="row-gap">
            <Activity size={18} color="var(--blue-600)" />
            <h2 style={{ margin: 0, fontSize: 18, color: 'var(--navy-900)' }}>
              System Health, Event Stream &amp; AI Review Audit
            </h2>
          </div>
          {integrations && (
            <div className="row-gap" style={{ fontSize: 12 }}>
              <span className="badge badge-available">
                Supabase: {integrations.supabase_configured ? 'Connected' : 'Unset'}
              </span>
              <span className="badge badge-active">Cache: {integrations.redis_mode}</span>
              <span className="badge badge-active">Mongo: {integrations.mongodb_mode}</span>
              <span className="badge badge-active">Queue: {integrations.messaging_mode}</span>
            </div>
          )}
        </div>

        {metrics && (
          <div className="stack-sm">
            <div className="grid-4" style={{ fontSize: 13 }}>
              <div className="card" style={{ background: 'var(--slate-50)' }}>
                <div style={{ color: 'var(--slate-500)' }}>API Requests</div>
                <strong style={{ fontSize: 20 }}>{metrics.api?.total_requests ?? 0}</strong>
              </div>
              <div className="card" style={{ background: 'var(--slate-50)' }}>
                <div style={{ color: 'var(--slate-500)' }}>Avg Latency</div>
                <strong style={{ fontSize: 20 }}>{metrics.api?.avg_latency_ms ?? 0} ms</strong>
              </div>
              <div className="card" style={{ background: 'var(--slate-50)' }}>
                <div style={{ color: 'var(--slate-500)' }}>HTTP Errors (4xx/5xx)</div>
                <strong style={{ fontSize: 20 }}>{metrics.api?.total_errors ?? 0}</strong>
              </div>
              <div className="card" style={{ background: 'var(--slate-50)' }}>
                <div style={{ color: 'var(--slate-500)' }}>Buffered Events</div>
                <strong style={{ fontSize: 20 }}>{metrics.events_buffered ?? 0}</strong>
              </div>
            </div>

            {(metrics.alerts || []).length > 0 && (
              <div className="alert-error">
                <span>
                  <strong>Active Monitoring Alerts:</strong>{' '}
                  {metrics.alerts.map((a) => `[${a.source}] ${a.message}`).join(' · ')}
                </span>
              </div>
            )}
          </div>
        )}

        <div className="grid-2">
          <div className="stack-xs">
            <div className="row-gap" style={{ fontWeight: 700, fontSize: 13 }}>
              <IdCard size={15} /> Driving Licence Verification Queue
            </div>
            {licences.length === 0 ? (
              <div style={{ fontSize: 13, color: 'var(--slate-500)' }}>
                No licence verification submissions queued in this session.
              </div>
            ) : (
              licences.map((lic) => (
                <div
                  key={lic.user_id}
                  className="row-between"
                  style={{ fontSize: 13, padding: '6px 0', borderBottom: '1px solid var(--slate-100)' }}
                >
                  <div>
                    <strong>{lic.masked_number}</strong> ({lic.issuing_country}) ·{' '}
                    <StatusBadge status={lic.verification_status} />
                  </div>
                  <div className="row-gap">
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => handleLicenceReview(lic.user_id, 'verified')}
                    >
                      Approve
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      onClick={() => handleLicenceReview(lic.user_id, 'rejected')}
                    >
                      Reject
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>

          <div className="stack-xs">
            <div className="row-gap" style={{ fontWeight: 700, fontSize: 13 }}>
              <Eye size={15} /> Recent AI Inspection Audit &amp; Events
            </div>
            {auditLogs.slice(0, 4).map((log) => (
              <div
                key={log.audit_id}
                className="row-between"
                style={{ fontSize: 12, padding: '6px 0', borderBottom: '1px solid var(--slate-100)' }}
              >
                <span>
                  {log.actor_type} · {log.overall_risk || log.decision}
                </span>
                <Link
                  to={`/bookings/${log.booking_id}/ai-comparison`}
                  className="btn btn-ghost btn-sm"
                >
                  Inspect
                </Link>
              </div>
            ))}
            {(eventsData?.events || []).slice(0, 4).map((ev) => (
              <div
                key={ev.event_id}
                style={{ fontSize: 12, color: 'var(--slate-600)', padding: '4px 0' }}
              >
                <strong>{ev.canonical_event || ev.event_type}</strong> ({ev.transport})
              </div>
            ))}
          </div>
        </div>

        <div className="stack-xs">
          <strong style={{ fontSize: 13, color: 'var(--navy-900)' }}>
            Mobile Vehicle Unlock Activity Logs
          </strong>
          {unlockLogs.length === 0 ? (
            <div style={{ fontSize: 12, color: 'var(--slate-500)' }}>
              No unlock activity logged in the current session.
            </div>
          ) : (
            unlockLogs.slice(0, 8).map((u) => (
              <div
                key={u.id || u.command_id}
                className="row-between"
                style={{ fontSize: 12, padding: '6px 0', borderBottom: '1px solid var(--slate-100)' }}
              >
                <span>
                  <strong>{u.command_id}</strong> · Vehicle {String(u.vehicle_id).slice(0, 8)} ·{' '}
                  {u.failure_reason || 'Simulated smart-lock unlocked'}
                </span>
                <StatusBadge status={u.lock_status || u.status} />
              </div>
            ))
          )}
        </div>
      </section>
    </div>
  )
}
