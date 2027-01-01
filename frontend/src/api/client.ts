import { useAuth } from '@/auth/store'
import type {
  AdminJobs,
  AdminStats,
  Currency,
  Explanation,
  Forecast,
  Holding,
  Instrument,
  JobRun,
  ModelCard,
  Overview,
  Portfolio,
  PriceRange,
  PriceSeries,
  Quote,
  Risk,
  SearchResult,
  SentimentSeries,
  Signal,
  SummaryState,
  User,
  VarMethod,
  WatchRow,
} from './types'

export const BASE: string = import.meta.env.VITE_API_BASE ?? '/api/v1'

export class ApiError extends Error {
  status: number
  requestId: string | null
  retryAfter: number | null
  constructor(status: number, message: string, requestId: string | null = null, retryAfter: number | null = null) {
    super(message)
    this.status = status
    this.requestId = requestId
    this.retryAfter = retryAfter
  }
}

// Cookie-authenticated endpoints reject requests without this header (CSRF protection)
const COOKIE_POST: RequestInit = {
  method: 'POST',
  credentials: 'include',
  headers: { 'X-Requested-With': 'fetch' },
}

/** Tabs share the refresh cookie and every refresh replaces it, so only one tab may refresh at a time: a
 * second use of the same token looks like theft to the server and ends the session. */
const exclusively = <T>(fn: () => Promise<T>): Promise<T> =>
  'locks' in navigator ? (navigator.locks.request('session-refresh', fn) as Promise<T>) : fn()

let inflight: Promise<boolean> | null = null

/** Trades the refresh cookie for a new access token, held in memory only. Concurrent callers share one call. */
export function refreshSession(): Promise<boolean> {
  inflight ??= exclusively(async () => {
    try {
      const res = await fetch(`${BASE}/auth/refresh`, COOKIE_POST)
      if (res.ok) {
        useAuth.setState({ token: ((await res.json()) as { access_token: string }).access_token })
        return true
      }
      // A rate limit or server hiccup doesn't mean the session is over
      if (res.status === 401 || res.status === 403) return false
      throw await errorFrom(res)
    } finally {
      inflight = null
    }
  })
  return inflight
}

async function errorFrom(res: Response): Promise<ApiError> {
  let message = res.status >= 500 ? 'The server had a problem' : res.statusText || 'Request failed'
  let id = res.headers.get('x-request-id')
  try {
    const { error } = (await res.json()) as { error?: { message?: string; request_id?: string } }
    message = error?.message ?? message
    id = error?.request_id || id
  } catch {
    /* not JSON, e.g. a proxy error page */
  }
  return new ApiError(res.status, message, id, Number(res.headers.get('retry-after')) || null)
}

async function request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const send = async () => {
    const { token } = useAuth.getState()
    try {
      return await fetch(`${BASE}${path}`, {
        method,
        credentials: 'include',
        body: body === undefined ? undefined : JSON.stringify(body),
        headers: {
          ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
      })
    } catch {
      throw new ApiError(0, "Can't reach the server. Check your connection.")
    }
  }
  let res = await send()
  if (res.status === 401 && useAuth.getState().token) {
    if (await refreshSession()) res = await send()
    else useAuth.getState().signedOut()
  }
  if (!res.ok) throw await errorFrom(res)
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T)
}

const enc = encodeURIComponent

export const api = {
  // session
  providers: () => request<{ providers: string[] }>('/auth/providers'),
  demo: async () => {
    const res = await fetch(`${BASE}/auth/demo`, COOKIE_POST)
    if (!res.ok) throw await errorFrom(res)
    useAuth.setState({ token: ((await res.json()) as { access_token: string }).access_token })
  },
  logout: async () => {
    const res = await fetch(`${BASE}/auth/logout`, COOKIE_POST)
    if (!res.ok) throw await errorFrom(res)
  },
  logoutAll: () => request<void>('/auth/logout-all', 'POST'),
  me: () => request<User>('/users/me'),
  updateMe: (default_currency: Currency) => request<User>('/users/me', 'PATCH', { default_currency }),
  deleteMe: () => request<void>('/users/me', 'DELETE'),
  exportMe: () => request<unknown>('/users/me/export'),
  unlink: (provider: string) => request<User>(`/users/me/identities/${provider}`, 'DELETE'),

  // market
  search: (q: string) => request<SearchResult[]>(`/instruments/search?q=${enc(q)}`),
  stock: (t: string) => request<Instrument>(`/stocks/${enc(t)}`),
  quote: (t: string) => request<Quote>(`/stocks/${enc(t)}/quote`),
  prices: (t: string, range: PriceRange) => request<PriceSeries>(`/stocks/${enc(t)}/prices?range=${range}`),
  signal: (t: string) => request<Signal>(`/stocks/${enc(t)}/signal`),
  explain: (t: string) => request<Explanation>(`/stocks/${enc(t)}/explain`),
  sentiment: (t: string, range: PriceRange) =>
    request<SentimentSeries>(`/stocks/${enc(t)}/sentiment?range=${range}`),
  forecast: (t: string) => request<Forecast>(`/stocks/${enc(t)}/forecast`),
  model: () => request<ModelCard>('/models/active'),

  // portfolios
  portfolios: () => request<Portfolio[]>('/portfolios'),
  createPortfolio: (p: { name: string; base_currency: Currency }) => request<Portfolio>('/portfolios', 'POST', p),
  createSample: () => request<Portfolio>('/portfolios/sample', 'POST'),
  renamePortfolio: (id: number, name: string) => request<Portfolio>(`/portfolios/${id}`, 'PATCH', { name }),
  deletePortfolio: (id: number) => request<void>(`/portfolios/${id}`, 'DELETE'),
  overview: (id: number) => request<Overview>(`/portfolios/${id}/overview`),
  history: (id: number) => request<{ date: string; value: number }[]>(`/portfolios/${id}/history`),
  risk: (id: number, method: VarMethod) => request<Risk>(`/portfolios/${id}/risk?method=${method}`),
  addHolding: (id: number, h: Omit<Holding, 'id'>) => request<Holding>(`/portfolios/${id}/holdings`, 'POST', h),
  updateHolding: (id: number, hid: number, h: { quantity: number; avg_price: number }) =>
    request<Holding>(`/portfolios/${id}/holdings/${hid}`, 'PATCH', h),
  deleteHolding: (id: number, hid: number) => request<void>(`/portfolios/${id}/holdings/${hid}`, 'DELETE'),
  summary: (id: number) => request<SummaryState>(`/portfolios/${id}/summary`),
  generateSummary: (id: number, regenerate: boolean) =>
    request<SummaryState>(`/portfolios/${id}/summary?regenerate=${regenerate}`, 'POST'),

  watchlist: () => request<WatchRow[]>('/watchlist'),
  watch: (ticker: string) => request<{ ticker: string }>('/watchlist', 'POST', { ticker }),
  unwatch: (ticker: string) => request<void>(`/watchlist/${enc(ticker)}`, 'DELETE'),

  // admin
  adminJobs: () => request<AdminJobs>('/admin/jobs'),
  adminStats: () => request<AdminStats>('/admin/stats'),
  runJob: (name: string) => request<JobRun>(`/admin/jobs/${name}/run`, 'POST'),
}
