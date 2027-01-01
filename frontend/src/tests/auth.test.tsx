import { screen, waitFor } from '@testing-library/react'
import { Route, Routes, useLocation } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { api, ApiError } from '@/api/client'
import { AuthProvider, ProtectedRoute, RoleRoute } from '@/auth/AuthProvider'
import { useAuth } from '@/auth/store'
import Login, { takeReturnPath } from '@/routes/Login'
import { mockApi, show, USER } from './utils'

const unauthorized = { status: 401, body: { error: { message: 'Session expired' } } }

describe('API client', () => {
  it('refreshes once for several expired requests and repeats them with the new token', async () => {
    useAuth.setState({ status: 'in', token: 'old', user: USER })
    const calls = mockApi({
      'GET /portfolios': [unauthorized, { body: [] }],
      'GET /watchlist': [unauthorized, { body: [] }],
      'POST /auth/refresh': { body: { access_token: 'new' } },
    })
    await Promise.all([api.portfolios(), api.watchlist()])
    expect(calls.filter((c) => c.path === '/auth/refresh')).toHaveLength(1)
    expect(calls.filter((c) => c.path === '/portfolios').map((c) => c.auth)).toEqual(['Bearer old', 'Bearer new'])
  })

  it('signs out when the session cannot be refreshed', async () => {
    useAuth.setState({ status: 'in', token: 'old', user: USER })
    mockApi({ 'GET /portfolios': unauthorized, 'POST /auth/refresh': unauthorized })
    await expect(api.portfolios()).rejects.toThrow('Session expired')
    expect(useAuth.getState()).toMatchObject({ status: 'out', token: null, user: null })
  })

  it('keeps the session when refreshing fails for a passing reason', async () => {
    useAuth.setState({ status: 'in', token: 'old', user: USER })
    mockApi({ 'GET /portfolios': unauthorized, 'POST /auth/refresh': { status: 503 } })
    await expect(api.portfolios()).rejects.toBeInstanceOf(ApiError)
    expect(useAuth.getState().status).toBe('in')
  })

  it('passes on the message, reference and wait time of an error', async () => {
    mockApi({
      'GET /portfolios': {
        status: 429,
        body: { error: { code: 'rate_limited', message: 'Too many requests', request_id: 'abc' } },
        headers: { 'retry-after': '30' },
      },
    })
    await expect(api.portfolios()).rejects.toMatchObject({ status: 429, message: 'Too many requests', requestId: 'abc', retryAfter: 30 })
  })

  it('never stores the token', async () => {
    mockApi({ 'POST /auth/demo': { body: { access_token: 'secret' } } })
    await api.demo()
    expect(useAuth.getState().token).toBe('secret')
    expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toContain('secret')
  })
})

describe('protected pages', () => {
  const Where = () => <p>at {useLocation().pathname}</p>
  const app = (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<Where />} />
        <Route path="/" element={<Where />} />
        <Route path="/secret" element={<ProtectedRoute>the secret</ProtectedRoute>} />
        <Route
          path="/admin"
          element={
            <ProtectedRoute>
              <RoleRoute role="admin">admin tools</RoleRoute>
            </ProtectedRoute>
          }
        />
      </Routes>
    </AuthProvider>
  )

  it('sends a signed-out visitor to the login page', async () => {
    mockApi({ 'POST /auth/refresh': unauthorized })
    show(app, '/secret')
    expect(await screen.findByText('at /login')).toBeInTheDocument()
  })

  it('restores the session from the cookie', async () => {
    mockApi({ 'POST /auth/refresh': { body: { access_token: 't' } }, 'GET /users/me': { body: USER } })
    show(app, '/secret')
    expect(screen.queryByText('the secret')).not.toBeInTheDocument()
    expect(await screen.findByText('the secret')).toBeInTheDocument()
  })

  it('offers a retry, not the login page, when the server is down', async () => {
    mockApi({ 'POST /auth/refresh': { status: 503 } })
    show(app, '/secret')
    expect(await screen.findByRole('button', { name: 'Try again' })).toBeInTheDocument()
  })

  it('keeps ordinary users out of admin pages', async () => {
    mockApi({ 'POST /auth/refresh': { body: { access_token: 't' } }, 'GET /users/me': { body: USER } })
    show(app, '/admin')
    expect(await screen.findByText('at /')).toBeInTheDocument()
  })
})

describe('login page', () => {
  it('shows only the configured providers and explains a failed sign-in', async () => {
    useAuth.setState({ status: 'out' })
    mockApi({ 'GET /auth/providers': { body: { providers: ['github'] } } })
    show(<Login />, '/login?error=denied')
    expect(await screen.findByRole('link', { name: 'Continue with GitHub' })).toHaveAttribute('href', '/api/v1/auth/github/login')
    expect(screen.queryByText(/Google/)).not.toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('Sign-in was cancelled')
  })

  it('only returns to paths inside the app', async () => {
    for (const [stored, expected] of [
      ['/stocks/AAPL', '/stocks/AAPL'],
      ['//evil.example', '/'],
      ['/\\evil.example', '/'],
      ['https://evil.example', '/'],
    ]) {
      sessionStorage.setItem('return-to', stored)
      expect(takeReturnPath()).toBe(expected)
    }
    await waitFor(() => expect(sessionStorage.getItem('return-to')).toBeNull())
  })
})
