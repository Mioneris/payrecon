import { Navigate, Route, Routes } from 'react-router'

import { RequireSession } from './auth/SessionContext'
import { Layout } from './components/Layout'
import { PanelLayout } from './components/PanelLayout'
import { Catalog } from './pages/Catalog'
import { History } from './pages/History'
import { Login } from './pages/Login'
import { Orders } from './pages/Orders'
import { Faults } from './pages/panel/Faults'
import { Reconciliation } from './pages/panel/Reconciliation'
import { TopUp } from './pages/TopUp'

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route
        element={
          <RequireSession>
            <Layout />
          </RequireSession>
        }
      >
        <Route index element={<Navigate to="/catalog" replace />} />
        <Route path="catalog" element={<Catalog />} />
        <Route path="orders" element={<Orders />} />
        <Route path="history" element={<History />} />
        <Route path="top-up" element={<TopUp />} />
      </Route>
      {/* Operator panels: outside the customer's session, keys on the proxy (D-0040). */}
      <Route path="panel" element={<PanelLayout />}>
        <Route index element={<Navigate to="/panel/reconciliation" replace />} />
        <Route path="reconciliation" element={<Reconciliation />} />
        <Route path="faults" element={<Faults />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
