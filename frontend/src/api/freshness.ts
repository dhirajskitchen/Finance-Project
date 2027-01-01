import { useQuery } from '@tanstack/react-query'
import { BASE } from './client'

/** Date of the newest stored price, for the "Data as of" label. Public endpoint; failures just hide it. */
export const useDataFreshness = (): string | null =>
  useQuery({
    queryKey: ['freshness'],
    queryFn: async () => {
      const body = (await (await fetch(`${BASE}/ready`)).json()) as { data_as_of: string | null }
      return body.data_as_of
    },
    staleTime: 600_000,
  }).data ?? null
