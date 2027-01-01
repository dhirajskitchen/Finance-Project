import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Tooltip } from 'radix-ui'
import { lazy, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Toaster } from 'sonner'
import { shouldRetry } from '@/api/hooks'
import { AuthProvider, ProtectedRoute, RoleRoute } from '@/auth/AuthProvider'
import AppShell from '@/components/layout/AppShell'
import { ErrorBoundary, FullPageLoader } from '@/components/states'
import { useTheme } from '@/lib/theme'
import AuthCallback from '@/routes/AuthCallback'
import Login from '@/routes/Login'
import NotFound from '@/routes/NotFound'

// Split by page, so the login screen doesn't load the charting library
const Dashboard = lazy(() => import('@/routes/Dashboard'))
const Portfolios = lazy(() => import('@/routes/Portfolios'))
const PortfolioDetail = lazy(() => import('@/routes/PortfolioDetail'))
const StockDetail = lazy(() => import('@/routes/StockDetail'))
const Watchlist = lazy(() => import('@/routes/Watchlist'))
const Settings = lazy(() => import('@/routes/Settings'))
const Admin = lazy(() => import('@/routes/Admin'))
const ModelCard = lazy(() => import('@/routes/ModelCard'))

const queryClient = new QueryClient({ defaultOptions: { queries: { staleTime: 60_000, retry: shouldRetry } } })

export default function App() {
  const theme = useTheme((s) => s.theme)
  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <Tooltip.Provider delayDuration={200}>
          <BrowserRouter>
            <AuthProvider>
              <Suspense fallback={<FullPageLoader />}>
                <Routes>
                  <Route path="/login" element={<Login />} />
                  <Route path="/auth/callback" element={<AuthCallback />} />
                  <Route path="/model-card" element={<ModelCard />} />
                  <Route path="/app" element={<Navigate to="/" replace />} />
                  <Route
                    element={
                      <ProtectedRoute>
                        <AppShell />
                      </ProtectedRoute>
                    }
                  >
                    <Route path="/" element={<Dashboard />} />
                    <Route path="/portfolios" element={<Portfolios />} />
                    <Route path="/portfolios/:id" element={<PortfolioDetail />} />
                    <Route path="/stocks/:ticker" element={<StockDetail />} />
                    <Route path="/watchlist" element={<Watchlist />} />
                    <Route path="/settings" element={<Settings />} />
                    <Route
                      path="/admin"
                      element={
                        <RoleRoute role="admin">
                          <Admin />
                        </RoleRoute>
                      }
                    />
                  </Route>
                  <Route path="*" element={<NotFound />} />
                </Routes>
              </Suspense>
            </AuthProvider>
          </BrowserRouter>
          <Toaster theme={theme} position="top-center" closeButton />
        </Tooltip.Provider>
      </QueryClientProvider>
    </ErrorBoundary>
  )
}
