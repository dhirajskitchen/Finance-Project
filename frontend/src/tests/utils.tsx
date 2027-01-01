import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { Tooltip } from 'radix-ui'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'
import type { User } from '@/api/types'

export const USER: User = {
  id: 1,
  email: 'ann@example.com',
  name: 'Ann',
  avatar_url: null,
  role: 'user',
  scopes: ['portfolio:read', 'portfolio:write', 'signals:read', 'summary:generate'],
  default_currency: 'USD',
  identities: [],
}

export function show(ui: ReactNode, path = '/') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <Tooltip.Provider>
        <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
      </Tooltip.Provider>
    </QueryClientProvider>,
  )
}

type Answer = { status?: number; body?: unknown; headers?: Record<string, string> }
export type Call = { method: string; path: string; body: unknown; auth: string | null }

/** Replaces fetch. Keys are "METHOD /path"; a list is answered in order, repeating its last entry. */
export function mockApi(routes: Record<string, Answer | Answer[]>) {
  const calls: Call[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const path = String(url).replace('/api/v1', '')
    const method = init?.method ?? 'GET'
    const key = `${method} ${path}`
    const seen = calls.filter((c) => `${c.method} ${c.path}` === key).length
    calls.push({
      method,
      path,
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
      auth: new Headers(init?.headers).get('authorization'),
    })
    const route = routes[key]
    if (!route) return Response.json({ error: { code: 'not_found', message: `No mock for ${key}` } }, { status: 404 })
    const a = Array.isArray(route) ? route[Math.min(seen, route.length - 1)] : route
    const status = a.status ?? 200
    return new Response(status === 204 ? null : JSON.stringify(a.body ?? {}), { status, headers: a.headers })
  })
  return calls
}
