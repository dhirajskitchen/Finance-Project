import type { UseQueryResult } from '@tanstack/react-query'
import { Clock, RefreshCw, TriangleAlert } from 'lucide-react'
import { Component, type ErrorInfo, type ReactNode } from 'react'
import { ApiError } from '@/api/client'
import { day, duration } from '@/lib/format'
import { Button } from './ui/button'
import { Skeleton } from './ui/misc'

export const Loading = ({ className = 'h-40' }: { className?: string }) => (
  <div role="status">
    <span className="sr-only">Loading…</span>
    <Skeleton className={className} />
  </div>
)

export function ErrorState({ error, onRetry }: { error: Error; onRetry?: () => void }) {
  const api = error instanceof ApiError ? error : null
  const limited = api?.status === 429
  return (
    <div role="alert" className="flex flex-col items-start gap-2 text-sm">
      <p className="flex items-center gap-2 font-medium">
        {limited ? <Clock className="size-4" aria-hidden /> : <TriangleAlert className="text-danger size-4" aria-hidden />}
        {error.message}
      </p>
      {limited && api.retryAfter && <p className="text-muted">You can try again in {duration(api.retryAfter)}.</p>}
      {onRetry && (
        <Button size="sm" onClick={onRetry}>
          <RefreshCw /> Retry
        </Button>
      )}
      {api?.requestId && !limited && <p className="text-muted">Reference for support: {api.requestId}</p>}
    </div>
  )
}

export const EmptyState = ({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) => (
  <div className="flex flex-col items-center gap-2 px-4 py-10 text-center">
    <p className="font-medium">{title}</p>
    {children && <p className="text-muted max-w-md text-sm">{children}</p>}
    {action && <div className="mt-2 flex flex-wrap justify-center gap-2">{action}</div>}
  </div>
)

export function StaleBanner({ asOf }: { asOf: string | null }) {
  const days = asOf ? Math.round((Date.now() - new Date(`${asOf}T00:00:00Z`).getTime()) / 86_400_000) : null
  return (
    <p role="status" className="bg-warn-bg text-warn-ink flex items-center gap-2 rounded-lg px-3 py-2 text-sm">
      <Clock className="size-4 shrink-0" aria-hidden />
      {days === null
        ? 'No prices have been loaded yet.'
        : `Prices were last updated ${days} days ago (${day(asOf)}). Figures below use those prices.`}
    </p>
  )
}

interface QueryViewProps<T> {
  query: UseQueryResult<T, Error>
  loading?: ReactNode
  /** Shown instead of an error when the API answers 404, which means "nothing here yet". */
  missing?: ReactNode
  children: (data: T) => ReactNode
}

/** Loading, missing, error and data in one place, so no view forgets one of them. */
export function QueryView<T>({ query, loading, missing, children }: QueryViewProps<T>) {
  if (query.data !== undefined) return children(query.data)
  if (query.isError) {
    if (missing && query.error instanceof ApiError && query.error.status === 404) return missing
    return <ErrorState error={query.error} onRetry={() => void query.refetch()} />
  }
  return loading ?? <Loading />
}

export const FullPageLoader = () => (
  <div role="status" className="text-muted grid min-h-dvh place-items-center">
    Loading…
  </div>
)

export const FullPageError = ({ onRetry }: { onRetry: () => void }) => (
  <div role="alert" className="grid min-h-dvh place-items-center p-6 text-center">
    <div>
      <h1 className="text-lg font-semibold">Something went wrong</h1>
      <p className="text-muted mt-1 mb-4">We couldn't load the app. It may be starting up; try again in a moment.</p>
      <Button onClick={onRetry}>
        <RefreshCw /> Try again
      </Button>
    </div>
  </div>
)

export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() {
    return { failed: true }
  }
  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(error, info.componentStack)
  }
  render() {
    return this.state.failed ? <FullPageError onRetry={() => window.location.reload()} /> : this.props.children
  }
}
