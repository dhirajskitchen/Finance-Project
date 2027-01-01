import { create } from 'zustand'
import type { User } from '@/api/types'

interface AuthState {
  /** loading: the session is being restored from the refresh cookie. error: that couldn't be determined. */
  status: 'loading' | 'in' | 'out' | 'error'
  /** In memory only: never written to local or session storage. */
  token: string | null
  user: User | null
  signedIn: (user: User) => void
  signedOut: () => void
}

export const useAuth = create<AuthState>((set) => ({
  status: 'loading',
  token: null,
  user: null,
  signedIn: (user) => set({ status: 'in', user }),
  signedOut: () => set({ status: 'out', user: null, token: null }),
}))

export const useCan = (scope: string) => useAuth((s) => s.user?.scopes.includes(scope) ?? false)
