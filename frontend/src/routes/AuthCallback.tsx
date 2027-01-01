import { Navigate } from 'react-router-dom'
import { useAuth } from '@/auth/store'
import { FullPageLoader } from '@/components/states'
import { useState } from 'react'
import { takeReturnPath } from './Login'

/** The API lands here after OAuth with the refresh cookie set. AuthProvider turns it into a session on load. */
export default function AuthCallback() {
  const status = useAuth((s) => s.status)
  const [target] = useState(takeReturnPath)
  if (status === 'loading') return <FullPageLoader />
  return <Navigate to={status === 'in' ? target : '/login?error=oauth'} replace />
}
