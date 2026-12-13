import {
  AlertCircle,
  CalendarCheck,
  CarFront,
  Compass,
  IdCard,
  LayoutDashboard,
  LogOut,
  Menu,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  User,
  X,
} from 'lucide-react'
import { useState } from 'react'
import { NavLink, useNavigate } from 'react-router-dom'
import { useRental } from '../context/useRental'

export function AppLayout({ title, subtitle, children }) {
  const {
    appMode,
    user,
    apiHealth,
    dataLoading,
    dataError,
    refreshApiHealth,
    syncFromBackend,
    enterDemoSandbox,
    exitDemoSandbox,
    logout,
    resetDemoData,
    toast,
  } = useRental()
  const [drawerOpen, setDrawerOpen] = useState(false)
  const navigate = useNavigate()

  const initials = (user?.name || 'FP')
    .split(' ')
    .map((part) => part[0])
    .join('')
    .slice(0, 2)
    .toUpperCase()

  const isAdminUser = user?.role === 'admin' || user?.role === 'fleet_manager'

  const handleLogout = async () => {
    const wasAdmin = isAdminUser
    await logout()
    navigate(wasAdmin ? '/admin/login' : '/login')
  }

  const handleDemoRoleSwitch = () => {
    const nextRole = user?.role === 'admin' ? 'customer' : 'admin'
    enterDemoSandbox(nextRole)
    navigate(nextRole === 'admin' ? '/admin' : '/dashboard')
    setDrawerOpen(false)
  }

  return (
    <div className="app-layout">
      {drawerOpen && (
        <div
          className="sidebar-backdrop"
          onClick={() => setDrawerOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside className={`sidebar ${drawerOpen ? 'open' : ''}`}>
        <div className="row-between" style={{ marginBottom: 4 }}>
          <div className="brand-row" style={{ flex: 1, marginBottom: 0 }}>
            <div className="brand-mark">
              <CarFront size={20} />
            </div>
            <div>
              <div className="brand-title">FleetPass</div>
              <div className="brand-sub">
                {isAdminUser ? 'Admin Operations' : 'Self-Service Car'}
              </div>
            </div>
          </div>
          {drawerOpen && (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              style={{ color: '#fff' }}
              onClick={() => setDrawerOpen(false)}
              aria-label="Close menu"
            >
              <X size={18} />
            </button>
          )}
        </div>

        {isAdminUser ? (
          <>
            <div className="nav-section-label">Admin Operations Portal</div>
            <nav className="nav-list">
              <NavLink
                to="/admin"
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                onClick={() => setDrawerOpen(false)}
              >
                <ShieldCheck size={17} /> Admin Dashboard
              </NavLink>
              <NavLink
                to="/vehicles"
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                onClick={() => setDrawerOpen(false)}
              >
                <CarFront size={17} /> Fleet Catalog
              </NavLink>
              <NavLink
                to="/bookings"
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                onClick={() => setDrawerOpen(false)}
              >
                <CalendarCheck size={17} /> All Bookings
              </NavLink>
            </nav>
          </>
        ) : (
          <>
            <div className="nav-section-label">Customer Portal</div>
            <nav className="nav-list">
              <NavLink
                to="/dashboard"
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                onClick={() => setDrawerOpen(false)}
              >
                <LayoutDashboard size={17} /> Dashboard
              </NavLink>
              <NavLink
                to="/vehicles"
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                onClick={() => setDrawerOpen(false)}
              >
                <CarFront size={17} /> Available Vehicles
              </NavLink>
              <NavLink
                to="/bookings"
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                onClick={() => setDrawerOpen(false)}
              >
                <CalendarCheck size={17} /> My Bookings
              </NavLink>
              <NavLink
                to="/licence"
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                onClick={() => setDrawerOpen(false)}
              >
                <IdCard size={17} /> Licence Check
              </NavLink>
              <NavLink
                to="/profile"
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                onClick={() => setDrawerOpen(false)}
              >
                <User size={17} /> Profile &amp; Deposits
              </NavLink>
              <NavLink
                to="/welcome"
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                onClick={() => setDrawerOpen(false)}
              >
                <Compass size={17} /> Self-Service Guide
              </NavLink>
            </nav>
          </>
        )}

        <div className="sidebar-footer">
          <div className="user-pill">
            <div className="user-avatar">{initials}</div>
            <div className="user-meta">
              <div className="user-name">{user?.name || 'Guest'}</div>
              <div className="user-role">
                {user?.role || 'customer'} · {appMode === 'demo' ? 'Demo Sandbox' : 'Live Account'}
              </div>
            </div>
          </div>

          {appMode === 'demo' && (
            <>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                style={{
                  background: 'var(--navy-800)',
                  color: '#fff',
                  borderColor: 'rgba(255,255,255,0.16)',
                }}
                onClick={handleDemoRoleSwitch}
              >
                <RefreshCw size={14} /> Switch to{' '}
                {user?.role === 'admin' ? 'Customer' : 'Admin'}
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                style={{
                  background: 'transparent',
                  color: '#93c5fd',
                  borderColor: 'rgba(147,197,253,0.3)',
                }}
                onClick={() => {
                  exitDemoSandbox()
                  navigate('/login')
                }}
              >
                Exit Demo → Live Login
              </button>
            </>
          )}

          <div className="row-gap" style={{ gap: 6 }}>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              style={{ color: 'rgba(255,255,255,0.75)', flex: 1 }}
              onClick={resetDemoData}
            >
              <RotateCcw size={14} /> {appMode === 'demo' ? 'Reset' : 'Sync'}
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              style={{ color: 'rgba(255,255,255,0.75)', flex: 1 }}
              onClick={handleLogout}
            >
              <LogOut size={14} /> Sign Out
            </button>
          </div>
        </div>
      </aside>

      <div className="main-column">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="mobile-menu-btn"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open navigation menu"
            >
              <Menu size={20} />
            </button>
            <div className="page-title-block">
              <h1>{title}</h1>
              {subtitle && <p>{subtitle}</p>}
            </div>
          </div>

          <div className="topbar-right">
            {appMode === 'demo' ? (
              <span className="badge badge-maintenance">
                Offline Demo Mode
              </span>
            ) : (
              <span className="badge badge-available">
                {isAdminUser ? 'Admin Portal · Live' : 'Live Account'}
              </span>
            )}

            <button
              type="button"
              className="api-pill"
              onClick={() => {
                refreshApiHealth()
                syncFromBackend()
              }}
              title="Refresh system status"
            >
              <span
                className={`api-dot ${apiHealth.status === 'healthy' ? 'healthy' : 'offline'}`}
              />
              {dataLoading
                ? 'Syncing...'
                : isAdminUser
                  ? apiHealth.detail
                  : apiHealth.customerLabel || 'Service Online'}
            </button>
          </div>
        </header>

        <main className="page-content">
          {dataError && appMode === 'live' && (
            <div className="alert-error" style={{ marginBottom: 18 }}>
              <AlertCircle size={16} />
              <span>{dataError}</span>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                style={{ marginLeft: 'auto' }}
                onClick={syncFromBackend}
              >
                Retry
              </button>
            </div>
          )}
          {children}
        </main>

        <footer className="app-footer no-print">
          <span>
            <strong>FleetPass</strong> · Self-Service Car Pickup &amp; Return Inspection
          </span>
          <span>INR GST Billing · 4-Side AI Inspection · Digital Key Security</span>
        </footer>
      </div>

      {toast && (
        <div className="toast-banner" role="status">
          <span>{toast.message}</span>
        </div>
      )}
    </div>
  )
}
