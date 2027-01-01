import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CircleCheck, CircleX, Hourglass, LoaderCircle, Play } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/api/client'
import type { JobRun } from '@/api/types'
import { KpiCard } from '@/components/cards/KpiCard'
import { QueryView } from '@/components/states'
import { DataTable } from '@/components/table'
import { Button } from '@/components/ui/button'
import { Card, CardHeader } from '@/components/ui/card'
import { ago, day, duration, pct } from '@/lib/format'

const STATUS = {
  queued: [Hourglass, 'Queued', 'text-muted'],
  running: [LoaderCircle, 'Running', 'text-accent'],
  success: [CircleCheck, 'Success', 'text-up-ink'],
  failed: [CircleX, 'Failed', 'text-danger'],
} as const

const Status = ({ run }: { run: JobRun | null }) => {
  if (!run) return <span className="text-muted">Never run</span>
  const [Icon, text, cls] = STATUS[run.status]
  return (
    <span className={`inline-flex items-center gap-1 ${cls}`}>
      <Icon className="size-4" aria-hidden /> {text}
    </span>
  )
}

const title = (s: string) => s[0].toUpperCase() + s.slice(1).replaceAll('_', ' ')
const details = (r: JobRun) =>
  Object.entries({ ...r.params, ...r.details })
    .filter(([k, v]) => k !== 'provider_usage' && !(Array.isArray(v) && v.length === 0))
    .map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : String(v)}`)
    .join('; ') || '–'
const took = (r: JobRun) => (r.duration_s === null ? '–' : r.duration_s < 1 ? 'under 1 second' : duration(Math.round(r.duration_s)))

export default function Admin() {
  const qc = useQueryClient()
  const jobs = useQuery({ queryKey: ['admin', 'jobs'], queryFn: api.adminJobs, refetchInterval: 5000 })
  const stats = useQuery({ queryKey: ['admin', 'stats'], queryFn: api.adminStats, refetchInterval: 30_000 })
  const run = useMutation({
    mutationFn: api.runJob,
    onSuccess: (r) => {
      toast.success(`${title(r.job_name)} queued`)
      return qc.invalidateQueries({ queryKey: ['admin', 'jobs'] })
    },
    onError: (e) => toast.error(e.message),
  })
  return (
    <div className="grid gap-4">
      <h1 className="text-xl font-semibold">Admin</h1>
      <QueryView query={stats}>
        {(s) => (
          <>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <KpiCard label="Users" value={s.users} note={`${s.portfolios} portfolios`} />
              <KpiCard label="Summaries generated" value={s.summaries} note={`${s.summaries_fallback} used the template`} />
              <KpiCard label="Headlines stored" value={s.headlines.toLocaleString('en-US')} note={`${s.headlines_unscored.toLocaleString('en-US')} waiting to be scored`} />
              <KpiCard
                label="Response time (median)"
                value={s.latency_ms ? `${s.latency_ms.p50} ms` : '–'}
                note={s.latency_ms && `95th percentile ${s.latency_ms.p95} ms`}
              />
            </div>
            {s.headlines_unscored > 500 && (
              <p role="alert" className="bg-warn-bg text-warn-ink rounded-lg px-3 py-2 text-sm">
                Many headlines are waiting for a score. Check that the score_sentiment job succeeds.
              </p>
            )}
          </>
        )}
      </QueryView>
      <Card>
        <CardHeader title="Scheduled jobs" hint="A single worker runs these one at a time." />
        <QueryView query={jobs}>
          {(j) => (
            <DataTable
              caption="Scheduled jobs"
              rows={j.jobs}
              rowKey={(r) => r.name}
              columns={[
                { key: 'name', header: 'Job', label: 'Job', cell: (r) => <strong className="font-medium">{title(r.name)}</strong> },
                { key: 'schedule', header: 'Schedule', label: 'Schedule', cell: (r) => r.schedule },
                { key: 'status', header: 'Last run', label: 'Last run', cell: (r) => <Status run={r.last_run} /> },
                { key: 'when', header: 'When', label: 'When', cell: (r) => (r.last_run ? ago(r.last_run.created_at) : '–') },
                { key: 'took', header: 'Took', label: 'Took', right: true, cell: (r) => (r.last_run ? took(r.last_run) : '–') },
                {
                  key: 'run',
                  header: <span className="sr-only">Actions</span>,
                  label: '',
                  cell: (r) => (
                    <div className="text-right">
                      <Button
                        size="sm"
                        aria-label={`Run ${title(r.name)} now`}
                        disabled={run.isPending || r.last_run?.status === 'queued' || r.last_run?.status === 'running'}
                        onClick={() => run.mutate(r.name)}
                      >
                        <Play /> Run now
                      </Button>
                    </div>
                  ),
                },
              ]}
            />
          )}
        </QueryView>
      </Card>
      <QueryView query={stats}>
        {(s) => (
          <>
            <div className="grid gap-4 lg:grid-cols-2">
              <Card>
                <CardHeader title="Data freshness" hint={`Signals computed up to ${day(s.signals_as_of)}`} />
                <DataTable
                  caption="Data freshness per exchange"
                  rows={s.freshness}
                  rowKey={(f) => f.exchange}
                  columns={[
                    { key: 'ex', header: 'Exchange', label: 'Exchange', cell: (f) => f.exchange },
                    { key: 'n', header: 'With prices', label: 'With prices', right: true, cell: (f) => `${f.with_prices} of ${f.tickers}` },
                    { key: 'new', header: 'Newest', label: 'Newest', cell: (f) => day(f.newest) },
                    { key: 'old', header: 'Furthest behind', label: 'Furthest behind', cell: (f) => day(f.oldest) },
                    { key: 'state', header: 'State', label: 'State', cell: (f) => (f.stale ? <span className="text-danger">Stale</span> : 'Current') },
                  ]}
                />
              </Card>
              <Card>
                <CardHeader title="Calls to outside services" hint="Jobs in the last 30 days, plus this API process since it started" />
                <DataTable
                  caption="Provider calls"
                  rows={s.provider_calls}
                  rowKey={(p) => p.provider}
                  columns={[
                    { key: 'p', header: 'Provider', label: 'Provider', cell: (p) => p.provider },
                    { key: 'c', header: 'Calls', label: 'Calls', right: true, cell: (p) => p.calls.toLocaleString('en-US') },
                    { key: 'e', header: 'Errors', label: 'Errors', right: true, cell: (p) => p.errors.toLocaleString('en-US') },
                  ]}
                />
                {s.provider_calls.length === 0 && <p className="text-muted text-sm">None recorded yet.</p>}
              </Card>
            </div>
            <Card>
              <CardHeader title="Model versions" hint="A retrained model goes live only if it doesn't do worse than the current one." />
              <DataTable
                caption="Model versions"
                rows={s.models}
                rowKey={(m) => m.version}
                columns={[
                  { key: 'v', header: 'Version', label: 'Version', cell: (m) => <span className="font-medium">{m.version}</span> },
                  { key: 'live', header: 'Status', label: 'Status', cell: (m) => (m.is_active ? <strong>Live</strong> : 'Not in use') },
                  { key: 'end', header: 'Data up to', label: 'Data up to', cell: (m) => day(m.train_end_date) },
                  { key: 'acc', header: 'Accuracy (guess)', label: 'Accuracy (guess)', right: true, cell: (m) => `${pct(m.holdout.accuracy)} (${pct(m.baseline.accuracy)})` },
                  { key: 'll', header: 'Log-loss (guess)', label: 'Log-loss (guess)', right: true, cell: (m) => `${m.holdout.log_loss?.toFixed(4)} (${m.baseline.log_loss?.toFixed(4)})` },
                ]}
              />
              {s.models.length === 0 && <p className="text-muted text-sm">The worker registers the bundled model when it first starts.</p>}
            </Card>
          </>
        )}
      </QueryView>
      <Card>
        <CardHeader title="Recent runs" />
        <QueryView query={jobs}>
          {(j) => (
            <>
            <DataTable
              caption="Recent job runs"
              rows={j.recent}
              rowKey={(r) => r.id}
              columns={[
                { key: 'name', header: 'Job', label: 'Job', cell: (r) => title(r.job_name) },
                { key: 'status', header: 'Status', label: 'Status', cell: (r) => <Status run={r} /> },
                { key: 'when', header: 'When', label: 'When', cell: (r) => ago(r.created_at) },
                { key: 'took', header: 'Took', label: 'Took', right: true, cell: took },
                { key: 'd', header: 'Details', label: 'Details', cell: (r) => <span className="text-muted line-clamp-2 break-words">{details(r)}</span> },
              ]}
            />
              {j.recent.length === 0 && <p className="text-muted py-3 text-sm">Nothing has run yet.</p>}
              </>
          )}
        </QueryView>
      </Card>
    </div>
  )
}
