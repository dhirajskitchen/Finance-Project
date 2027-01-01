import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import { useAuth } from '@/auth/store'

// Browser features jsdom lacks
class Observer {
  observe() {}
  unobserve() {}
  disconnect() {}
}
vi.stubGlobal('ResizeObserver', Observer)
Element.prototype.scrollIntoView = () => {}
Element.prototype.hasPointerCapture = () => false

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  useAuth.setState({ status: 'loading', token: null, user: null })
  localStorage.clear()
  sessionStorage.clear()
})
