import { Navigate, useLocation } from 'react-router-dom'
import { useRental } from '../context/useRental'

export function ProtectedRoute({ children, allowedRoles = null }) {
  const { user } = useRental()
  const location = useLocation()

  if (!user) {
    const loginPath = location.pathname.startsWith('/admin') ? '/admin/login' : '/login'
    return <Navigate to={loginPath} state={{ from: location.pathname }} replace />
  }

  if (Array.isArray(allowedRoles) && allowedRoles.length > 0 && !allowedRoles.includes(user.role)) {
    const fallbackPath =
      user.role === 'admin' || user.role === 'fleet_manager' ? '/admin' : '/dashboard'
    return <Navigate to={fallbackPath} replace />
  }

  return children
}
