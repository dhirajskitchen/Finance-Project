import { useMutation, useQuery } from '@tanstack/react-query'
import { Navigate, useLocation, useSearchParams } from 'react-router-dom'
import { api, BASE } from '@/api/client'
import { restoreSession } from '@/auth/AuthProvider'
import { useAuth } from '@/auth/store'
import { Disclaimer, ThemeToggle } from '@/components/layout/AppShell'
import { FullPageLoader } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'

const ERRORS: Record<string, string> = {
  denied: 'Sign-in was cancelled. Nothing was shared.',
  email: 'That account has no verified email address. Verify it with the provider, then try again.',
  unavailable: "That sign-in provider isn't available right now. Try again later or use the demo.",
  oauth: "Sign-in didn't complete. Please try again.",
}
const NAMES: Record<string, string> = { google: 'Google', github: 'GitHub' }
const RETURN_KEY = 'return-to'

/** Where to go after signing in. Only paths within this app are accepted. */
export function takeReturnPath(): string {
  const path = sessionStorage.getItem(RETURN_KEY)
  sessionStorage.removeItem(RETURN_KEY)
  return path && /^\/(?![/\\])/.test(path) ? path : '/'
}

export default function Login() {
  const status = useAuth((s) => s.status)
  const error = useSearchParams()[0].get('error')
  const from = (useLocation().state as { from?: string } | null)?.from
  const providers = useQuery({ queryKey: ['providers'], queryFn: api.providers, staleTime: Infinity })
  const demo = useMutation({
    mutationFn: api.demo,
    onSuccess: async () => useAuth.getState().signedIn(await api.me()),
  })

  if (status === 'loading') return <FullPageLoader />
  if (status === 'in') return <Navigate to={from ?? '/'} replace />

  return (
    <div className="flex min-h-dvh flex-col">
      <div className="flex justify-end p-3">
        <ThemeToggle />
      </div>
      <main className="mx-auto grid w-full max-w-md flex-1 content-center gap-5 px-4 pb-16">
        <div>
          <img src="/favicon.svg" alt="" className="mb-4 size-10" />
          <h1 className="text-2xl font-semibold tracking-tight">Portfolio Risk &amp; Signals</h1>
          <p className="text-muted mt-1.5">See how risky your portfolio is, what a model thinks of each stock, and exactly why it thinks so.</p>
        </div>
        {(error || status === 'error' || demo.isError) && (
          <p role="alert" className="border-danger rounded-lg border px-3 py-2 text-sm">
            {error ? (ERRORS[error] ?? ERRORS.oauth) : (demo.error?.message ?? "We couldn't check whether you're signed in.")}
          </p>
        )}
        <Card className="grid gap-2.5">
          {providers.data?.providers.map((p) => (
            <Button key={p} asChild size="lg" variant="primary">
              <a href={`${BASE}/auth/${p}/login`} onClick={() => from && sessionStorage.setItem(RETURN_KEY, from)}>
                Continue with {NAMES[p]}
              </a>
            </Button>
          ))}
          {providers.isError && (
            <p className="text-sm">
              Sign-in options couldn't be loaded.{' '}
              <button type="button" className="underline" onClick={() => void Promise.all([providers.refetch(), restoreSession()])}>
                Retry
              </button>
            </p>
          )}
          <Button size="lg" disabled={demo.isPending} onClick={() => demo.mutate()}>
            {demo.isPending ? 'Opening the demo…' : 'Try the demo'}
          </Button>
          <p className="text-muted text-sm">The demo is a shared, read-only account with sample portfolios.</p>
        </Card>
        <p className="text-muted text-sm">
          When you sign in we store your email, name and picture, plus what you add here. You can export or delete all of it in Settings.
        </p>
        <Disclaimer />
      </main>
    </div>
  )
}
