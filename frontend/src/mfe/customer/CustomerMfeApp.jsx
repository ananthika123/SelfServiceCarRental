import { Navigate, Route, Routes } from 'react-router-dom'
import { ProtectedRoute } from '../../components/ProtectedRoute'
import { AiComparisonPage } from '../../pages/AiComparisonPage'
import { BookingDetailsPage } from '../../pages/BookingDetailsPage'
import { BookingPaymentPage } from '../../pages/BookingPaymentPage'
import { BookingsPage } from '../../pages/BookingsPage'
import { CustomerDashboardPage } from '../../pages/CustomerDashboardPage'
import { DigitalUnlockPage } from '../../pages/DigitalUnlockPage'
import { LandingPage } from '../../pages/LandingPage'
import { LicenceVerificationPage } from '../../pages/LicenceVerificationPage'
import { PickupConfirmationPage } from '../../pages/PickupConfirmationPage'
import { PickupInspectionPage } from '../../pages/PickupInspectionPage'
import { ProfilePage } from '../../pages/ProfilePage'
import { ReturnInspectionPage } from '../../pages/ReturnInspectionPage'
import { ReturnMetricsPage } from '../../pages/ReturnMetricsPage'
import { ReturnReceiptPage } from '../../pages/ReturnReceiptPage'
import { VehicleDetailsPage } from '../../pages/VehicleDetailsPage'
import { VehiclesPage } from '../../pages/VehiclesPage'

export default function CustomerMfeApp() {
  return (
    <Routes>
      <Route index element={<Navigate to="/dashboard" replace />} />
      <Route path="welcome" element={<LandingPage />} />
      <Route
        path="licence"
        element={
          <ProtectedRoute>
            <LicenceVerificationPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="profile"
        element={
          <ProtectedRoute>
            <ProfilePage />
          </ProtectedRoute>
        }
      />
      <Route
        path="bookings/:bookingId/unlock"
        element={
          <ProtectedRoute>
            <DigitalUnlockPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="bookings/:bookingId/ai-comparison"
        element={
          <ProtectedRoute>
            <AiComparisonPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="dashboard"
        element={
          <ProtectedRoute>
            <CustomerDashboardPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="bookings"
        element={
          <ProtectedRoute>
            <BookingsPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="bookings/:bookingId"
        element={
          <ProtectedRoute>
            <BookingDetailsPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="vehicles"
        element={
          <ProtectedRoute>
            <VehiclesPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="vehicles/:vehicleId"
        element={
          <ProtectedRoute>
            <VehicleDetailsPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="bookings/:bookingId/pickup-inspection"
        element={
          <ProtectedRoute>
            <PickupInspectionPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="bookings/:bookingId/pickup-confirmation"
        element={
          <ProtectedRoute>
            <PickupConfirmationPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="bookings/:bookingId/return-inspection"
        element={
          <ProtectedRoute>
            <ReturnInspectionPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="bookings/:bookingId/return-metrics"
        element={
          <ProtectedRoute>
            <ReturnMetricsPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="bookings/:bookingId/receipt"
        element={
          <ProtectedRoute>
            <ReturnReceiptPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="bookings/:bookingId/payment"
        element={
          <ProtectedRoute>
            <BookingPaymentPage />
          </ProtectedRoute>
        }
      />
      <Route path="*" element={<Navigate to="/dashboard" replace />} />
    </Routes>
  )
}
