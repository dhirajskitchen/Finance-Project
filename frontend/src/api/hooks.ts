import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, ApiError } from './client'
import type { Overview, PriceRange, SearchResult, VarMethod, WatchRow } from './types'

const MINUTE = 60_000
const HOUR = 60 * MINUTE

export const usePortfolios = () => useQuery({ queryKey: ['portfolios'], queryFn: api.portfolios })

/** Polls while a newly added ticker is still waiting for its first prices. */
export const useOverview = (id: number | undefined) =>
  useQuery({
    queryKey: ['portfolio', id, 'overview'],
    queryFn: () => api.overview(id!),
    enabled: id !== undefined,
    refetchInterval: (q) =>
      q.state.dataUpdateCount < 40 && q.state.data?.positions.some((p) => p.price === null) ? 4000 : false,
  })

export const useHistory = (id: number | undefined) =>
  useQuery({
    queryKey: ['portfolio', id, 'history'],
    queryFn: () => api.history(id!),
    enabled: id !== undefined,
  })

export const useRisk = (id: number | undefined, method: VarMethod = 'historical') =>
  useQuery({
    queryKey: ['portfolio', id, 'risk', method],
    queryFn: () => api.risk(id!, method),
    enabled: id !== undefined,
    placeholderData: (prev, q) => (q?.queryKey[1] === id ? prev : undefined), // keep charts up while switching method
  })

export const useSummary = (id: number) =>
  useQuery({ queryKey: ['portfolio', id, 'summary'], queryFn: () => api.summary(id) })

export const useStock = (t: string) =>
  useQuery({ queryKey: ['stock', t], queryFn: () => api.stock(t), staleTime: HOUR })
export const useQuote = (t: string) =>
  useQuery({ queryKey: ['stock', t, 'quote'], queryFn: () => api.quote(t), staleTime: MINUTE })
export const usePrices = (t: string, range: PriceRange) =>
  useQuery({ queryKey: ['stock', t, 'prices', range], queryFn: () => api.prices(t, range), staleTime: 10 * MINUTE })
export const useSignal = (t: string) =>
  useQuery({ queryKey: ['stock', t, 'signal'], queryFn: () => api.signal(t), staleTime: HOUR })
export const useExplain = (t: string) =>
  useQuery({ queryKey: ['stock', t, 'explain'], queryFn: () => api.explain(t), staleTime: HOUR })
export const useSentiment = (t: string, range: PriceRange) =>
  useQuery({
    queryKey: ['stock', t, 'sentiment', range],
    queryFn: () => api.sentiment(t, range),
    staleTime: 10 * MINUTE,
  })
export const useForecast = (t: string, enabled: boolean) =>
  useQuery({ queryKey: ['stock', t, 'forecast'], queryFn: () => api.forecast(t), staleTime: HOUR, enabled })
export const useModel = () => useQuery({ queryKey: ['model'], queryFn: api.model, staleTime: HOUR })

/** Everything computed from holdings goes stale together. */
export function useRefreshPortfolio(id: number) {
  const qc = useQueryClient()
  return () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: ['portfolio', id] }),
      qc.invalidateQueries({ queryKey: ['portfolios'] }),
    ])
}

export function useUpdateHolding(id: number) {
  const qc = useQueryClient()
  const refresh = useRefreshPortfolio(id)
  const key = ['portfolio', id, 'overview']
  return useMutation({
    mutationFn: (h: { id: number; quantity: number; avg_price: number }) =>
      api.updateHolding(id, h.id, { quantity: h.quantity, avg_price: h.avg_price }),
    onMutate: async (h) => {
      await qc.cancelQueries({ queryKey: key })
      const before = qc.getQueryData<Overview>(key)
      qc.setQueryData<Overview>(key, (o) =>
        o && {
          ...o,
          positions: o.positions.map((p) =>
            p.id === h.id
              ? {
                  ...p,
                  quantity: h.quantity,
                  avg_price: h.avg_price,
                  value: p.price === null ? null : p.price * h.quantity,
                  pnl: p.price === null ? null : (p.price - h.avg_price) * h.quantity,
                  pnl_pct: p.price === null || h.avg_price === 0 ? null : p.price / h.avg_price - 1,
                }
              : p,
          ),
        },
      )
      return { before }
    },
    onError: (e, _h, ctx) => {
      qc.setQueryData(key, ctx?.before)
      toast.error(`Couldn't save the change: ${e.message}`)
    },
    onSettled: refresh,
  })
}

export function useDeleteHolding(id: number) {
  const qc = useQueryClient()
  const refresh = useRefreshPortfolio(id)
  const key = ['portfolio', id, 'overview']
  return useMutation({
    mutationFn: (hid: number) => api.deleteHolding(id, hid),
    onMutate: async (hid) => {
      await qc.cancelQueries({ queryKey: key })
      const before = qc.getQueryData<Overview>(key)
      qc.setQueryData<Overview>(key, (o) => o && { ...o, positions: o.positions.filter((p) => p.id !== hid) })
      return { before }
    },
    onError: (e, _h, ctx) => {
      qc.setQueryData(key, ctx?.before)
      toast.error(`Couldn't remove it: ${e.message}`)
    },
    onSettled: refresh,
  })
}

export const useWatchlist = () =>
  useQuery({
    queryKey: ['watchlist'],
    queryFn: api.watchlist,
    refetchInterval: (q) =>
      q.state.dataUpdateCount < 40 && q.state.data?.some((r) => r.price === null) ? 4000 : false,
  })

export function useToggleWatch() {
  const qc = useQueryClient()
  const key = ['watchlist']
  return useMutation({
    mutationFn: async ({ item, on }: { item: Pick<SearchResult, 'symbol' | 'name' | 'sector' | 'currency'>; on: boolean }) => {
      if (on) await api.watch(item.symbol)
      else await api.unwatch(item.symbol)
    },
    onMutate: async ({ item, on }) => {
      await qc.cancelQueries({ queryKey: key })
      const before = qc.getQueryData<WatchRow[]>(key)
      qc.setQueryData<WatchRow[]>(key, (rows) => {
        if (!rows) return rows
        const rest = rows.filter((r) => r.ticker !== item.symbol)
        if (!on) return rest
        const blank = { price: null, price_date: null, day_change_pct: null, signal: null, sentiment: null, sparkline: [] }
        return [...rest, { ticker: item.symbol, name: item.name, sector: item.sector, currency: item.currency, ...blank }]
      })
      return { before }
    },
    onError: (e, _v, ctx) => {
      qc.setQueryData(key, ctx?.before)
      toast.error(`Couldn't update your watchlist: ${e.message}`)
    },
    onSettled: () => qc.invalidateQueries({ queryKey: key }),
  })
}

/** Retry network trouble and server errors once; 4xx answers won't change by asking again. */
export const shouldRetry = (count: number, e: Error) =>
  count < 1 && !(e instanceof ApiError && e.status >= 400 && e.status < 500)
