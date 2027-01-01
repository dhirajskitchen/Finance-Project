import { useMutation, useQueryClient } from '@tanstack/react-query'
import { RefreshCw, Sparkles } from 'lucide-react'
import { api } from '@/api/client'
import { useSummary } from '@/api/hooks'
import type { Json, SummaryState } from '@/api/types'
import { useCan } from '@/auth/store'
import { ErrorState, QueryView } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Card, CardHeader } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/misc'
import { dateTime, duration } from '@/lib/format'

const sentence = (k: string) => k[0].toUpperCase() + k.slice(1)

function Figure({ value }: { value: Json }) {
  if (Array.isArray(value)) {
    return value.length === 0 ? 'None' : value.map((v, i) => <div key={i}>{<Figure value={v} />}</div>)
  }
  if (value !== null && typeof value === 'object') {
    return Object.entries(value)
      .map(([k, v]) => (k === 'ticker' || k === 'sector' ? String(v) : `${k} ${String(v)}`))
      .join(', ')
  }
  return String(value)
}

export default function SummaryPanel({ portfolioId, empty }: { portfolioId: number; empty?: boolean }) {
  const qc = useQueryClient()
  const key = ['portfolio', portfolioId, 'summary']
  const query = useSummary(portfolioId)
  const allowed = useCan('summary:generate')
  const generate = useMutation({
    mutationFn: (regenerate: boolean) => api.generateSummary(portfolioId, regenerate),
    onSuccess: (s) => qc.setQueryData<SummaryState>(key, s),
  })

  return (
    <Card aria-busy={generate.isPending}>
      <CardHeader title="Explain my portfolio" hint="Numbers come from the app's calculations; the AI only writes the explanation." />
      <QueryView query={query}>
        {({ summary, quota }) => {
          const left = quota.remaining
          const reset = Math.max(60, (new Date(quota.resets_at).getTime() - Date.now()) / 1000)
          return (
            <>
              {generate.isPending ? (
                <div role="status" className="grid gap-2.5 py-1">
                  <span className="sr-only">Writing your summary…</span>
                  {['w-full', 'w-11/12', 'w-4/5', 'mt-3 w-full', 'w-3/4'].map((w, i) => (
                    <Skeleton key={i} className={`h-4 ${w}`} />
                  ))}
                </div>
              ) : (
                summary && (
                  <div aria-live="polite">
                    {summary.fallback_used && (
                      <p className="bg-sunken mb-3 rounded-lg px-3 py-2 text-sm">
                        This is a standard summary filled in from your figures. The AI version was unavailable or didn't pass our number check.
                      </p>
                    )}
                    <div className="grid max-w-prose gap-3">
                      {summary.text
                        .split(/\n+/)
                        .filter((p) => p.trim())
                        .map((p, i) => (
                          <p key={i}>{p}</p>
                        ))}
                    </div>
                    <p className="text-muted mt-3 text-sm">Generated from figures computed on {dateTime(summary.created_at)}.</p>
                    <details className="mt-3 text-sm">
                      <summary className="cursor-pointer font-medium">Figures used</summary>
                      <dl className="mt-2 grid gap-x-6 gap-y-1.5 sm:grid-cols-[2fr_3fr]">
                        {Object.entries(summary.figures).map(([k, v]) => (
                          <div key={k} className="border-line max-sm:border-b max-sm:pb-1.5 sm:contents">
                            <dt className="text-muted">{sentence(k)}</dt>
                            <dd>
                              <Figure value={v} />
                            </dd>
                          </div>
                        ))}
                      </dl>
                    </details>
                  </div>
                )
              )}
              {generate.isError && (
                <div className="mt-3">
                  <ErrorState error={generate.error} />
                </div>
              )}
              {allowed && (
                <div className="mt-4 flex flex-wrap items-center gap-3">
                  <Button
                    variant={summary ? 'outline' : 'primary'}
                    disabled={generate.isPending || empty || (left === 0 && !!summary)}
                    onClick={() => generate.mutate(!!summary)}
                  >
                    {summary ? <RefreshCw /> : <Sparkles />} {summary ? 'Regenerate' : 'Explain my portfolio'}
                  </Button>
                  <span className="text-muted text-sm">
                    {empty
                      ? 'Add a holding first.'
                      : `${left} of ${quota.limit} summaries left today${left === 0 ? `; resets in ${duration(reset)}` : ''}`}
                  </span>
                </div>
              )}
            </>
          )
        }}
      </QueryView>
    </Card>
  )
}
