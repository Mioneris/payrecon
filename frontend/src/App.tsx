import { Navigate, Route, Routes } from 'react-router'

import { RequireSession } from './auth/SessionContext'
import { Layout } from './components/Layout'
import { Catalog } from './pages/Catalog'
import { History } from './pages/History'
import { Login } from './pages/Login'
import { Orders } from './pages/Orders'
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
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
