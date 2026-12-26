import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { useEffect } from 'react'
import { AuthProvider, useAuth } from './context/AuthContext'
import { ToastProvider } from './context/ToastContext'
import { OfflineProvider } from './context/OfflineContext'
import { Layout } from './components/Layout'
import { Spinner } from './components/ui'
import { Icon } from './components/Icons'
import { LoginPage } from './pages/Login'
import { DashboardPage } from './pages/Dashboard'
import { LiveMonitorPage } from './pages/LiveMonitor'
import { MapPage } from './pages/MapPage'
import { ReportPage } from './pages/Report'
import { NearMissPage } from './pages/NearMiss'
import { RiderSafetyPage } from './pages/RiderSafety'
import { EmergencyPage } from './pages/Emergency'
import { HistoryPage } from './pages/History'
import { AnalyticsPage } from './pages/Analytics'
import { AdminPage } from './pages/Admin'
import { SettingsPage } from './pages/Settings'
import { NotFoundPage } from './pages/NotFound'

function ScrollToTop() {
  const { pathname } = useLocation()
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [pathname])
  return null
}

function ProtectedRoute({ adminOnly = false }: { adminOnly?: boolean }) {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading) {
    return (
      <div className="boot-screen">
        <div className="boot-brand">
          <span className="brand-logo">
            <Icon name="shield" size={26} />
          </span>
          <div>
            <strong>ROADGUARD AI</strong>
            <span className="muted small">Road safety intelligence</span>
          </div>
        </div>
        <Spinner label="Checking your session…" />
      </div>
    )
  }
  if (!user) return <Navigate to="/login" replace state={{ from: location }} />
  if (adminOnly && user.role !== 'admin') return <Navigate to="/" replace />
  return <Outlet />
}

function Shell() {
  return (
    <OfflineProvider>
      <Layout />
    </OfflineProvider>
  )
}

export function App() {
  return (
    <BrowserRouter>
      <ScrollToTop />
      <AuthProvider>
        <ToastProvider>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route element={<ProtectedRoute />}>
              <Route element={<Shell />}>
                <Route index element={<DashboardPage />} />
                <Route path="monitor" element={<LiveMonitorPage />} />
                <Route path="map" element={<MapPage />} />
                <Route path="report" element={<ReportPage />} />
                <Route path="near-miss" element={<NearMissPage />} />
                <Route path="rider" element={<RiderSafetyPage />} />
                <Route path="emergency" element={<EmergencyPage />} />
                <Route path="history" element={<HistoryPage />} />
                <Route path="settings" element={<SettingsPage />} />
              </Route>
            </Route>
            <Route element={<ProtectedRoute adminOnly />}>
              <Route element={<Shell />}>
                <Route path="analytics" element={<AnalyticsPage />} />
                <Route path="admin" element={<AdminPage />} />
              </Route>
            </Route>
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </ToastProvider>
      </AuthProvider>
    </BrowserRouter>
  )
}
