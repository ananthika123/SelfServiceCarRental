import { Suspense, lazy } from 'react'
import { Route, Routes } from 'react-router-dom'
import { AuthPage } from './pages/AuthPage'

const CustomerMfeApp = lazy(() => import('./mfe/customer/CustomerMfeApp'))
const AdminMfeApp = lazy(() => import('./mfe/admin/AdminMfeApp'))

function MfeFallback() {
  return (
    <div style={{ padding: 32, textAlign: 'center', color: 'var(--slate-600)' }}>
      Loading module...
    </div>
  )
}

export function App() {
  return (
    <Suspense fallback={<MfeFallback />}>
      <Routes>
        <Route path="/login" element={<AuthPage portal="customer" />} />
        <Route path="/admin/login" element={<AuthPage portal="admin" />} />
        <Route path="/admin/*" element={<AdminMfeApp />} />
        <Route path="/*" element={<CustomerMfeApp />} />
      </Routes>
    </Suspense>
  )
}

export default App
