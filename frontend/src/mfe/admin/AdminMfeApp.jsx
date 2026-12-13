import { Navigate, Route, Routes } from 'react-router-dom'
import { ProtectedRoute } from '../../components/ProtectedRoute'
import { AdminDashboardPage } from '../../pages/AdminDashboardPage'

export default function AdminMfeApp() {
  return (
    <Routes>
      <Route
        index
        element={
          <ProtectedRoute allowedRoles={['admin', 'fleet_manager']}>
            <AdminDashboardPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="*"
        element={
          <ProtectedRoute allowedRoles={['admin', 'fleet_manager']}>
            <Navigate to="/admin" replace />
          </ProtectedRoute>
        }
      />
    </Routes>
  )
}
