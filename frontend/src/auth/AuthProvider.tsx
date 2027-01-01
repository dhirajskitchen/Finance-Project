import { useQueryClient } from '@tanstack/react-query'
import { useEffect, type ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { api, refreshSession } from '@/api/client'
import { FullPageError, FullPageLoader } from '@/components/states'
import { useAuth } from './store'

/** Call after any sign-in: refresh cookie -> access token -> profile. */
export async function restoreSession(): Promise<void> {
  try {
    if (await refreshSession()) useAuth.getState().signedIn(await api.me())
    else useAuth.getState().signedOut()
  } catch {
    useAuth.setState({ status: 'error' })
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  useEffect(() => {
    void restoreSession()
    // However the session ends, cached data must not be visible to the next person who signs in
    return useAuth.subscribe((s, prev) => {
      if (prev.status === 'in' && s.status === 'out') qc.clear()
    })
  }, [qc])
  return children
}

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const status = useAuth((s) => s.status)
  const location = useLocation()
  if (status === 'loading') return <FullPageLoader />
  if (status === 'error') return <FullPageError onRetry={() => void restoreSession()} />
  if (status === 'out') return <Navigate to="/login" replace state={{ from: location.pathname }} />
  return children
}

/** Convenience only: the API checks the role on every admin request. */
export function RoleRoute({ role, children }: { role: 'admin'; children: ReactNode }) {
  const user = useAuth((s) => s.user)
  return user?.role === role ? children : <Navigate to="/" replace />
}
