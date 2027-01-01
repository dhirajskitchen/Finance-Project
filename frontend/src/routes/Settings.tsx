import { useMutation, useQuery } from '@tanstack/react-query'
import { Download, Trash2 } from 'lucide-react'
import { useEffect } from 'react'
import { useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { api, BASE } from '@/api/client'
import type { Currency, User } from '@/api/types'
import { useAuth } from '@/auth/store'
import { Button } from '@/components/ui/button'
import { Card, CardHeader } from '@/components/ui/card'
import { Confirm } from '@/components/ui/dialog'
import { Field, Select } from '@/components/ui/form'
import { Segmented } from '@/components/ui/misc'
import { useTheme } from '@/lib/theme'

const NAMES: Record<string, string> = { google: 'Google', github: 'GitHub' }
const LINK_ERRORS: Record<string, string> = {
  in_use: 'That account is already connected to a different user.',
  denied: 'Connecting was cancelled.',
  email: 'That account has no verified email address.',
  unavailable: "That provider isn't available right now.",
}

function ConnectedAccounts({ user }: { user: User }) {
  const available = useQuery({ queryKey: ['providers'], queryFn: api.providers, staleTime: Infinity }).data?.providers ?? []
  const unlink = useMutation({
    mutationFn: api.unlink,
    onSuccess: (u) => useAuth.getState().signedIn(u),
    onError: (e) => toast.error(e.message),
  })
  const all = [...new Set([...user.identities.map((i) => i.provider), ...available])]
  return (
    <Card>
      <CardHeader title="Connected accounts" hint="Any of these signs you in to this same account." />
      <ul className="grid gap-3">
        {all.map((p) => {
          const linked = user.identities.find((i) => i.provider === p)
          const only = user.identities.length === 1
          return (
            <li key={p} className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="font-medium">{NAMES[p] ?? p}</p>
                <p className="text-muted text-sm">{linked ? linked.email : 'Not connected'}</p>
              </div>
              {linked ? (
                <Button size="sm" disabled={only || unlink.isPending} title={only ? 'Your only way to sign in' : undefined} onClick={() => unlink.mutate(p)}>
                  Disconnect
                </Button>
              ) : (
                <Button size="sm" asChild>
                  <a href={`${BASE}/auth/${p}/login?link=true`}>Connect</a>
                </Button>
              )}
            </li>
          )
        })}
      </ul>
    </Card>
  )
}

function YourData({ demo }: { demo: boolean }) {
  const signedOut = useAuth((s) => s.signedOut)
  const download = useMutation({
    mutationFn: api.exportMe,
    onSuccess: (data) => {
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
      Object.assign(document.createElement('a'), { href: url, download: 'my-portfolio-data.json' }).click()
      URL.revokeObjectURL(url)
    },
    onError: (e) => toast.error(e.message),
  })
  const everywhere = useMutation({ mutationFn: api.logoutAll, onSuccess: signedOut, onError: (e) => toast.error(e.message) })
  const remove = useMutation({
    mutationFn: api.deleteMe,
    onSuccess: () => {
      toast.success('Your account and data were deleted')
      signedOut()
    },
    onError: (e) => toast.error(e.message),
  })
  return (
    <Card>
      <CardHeader title="Your data and sessions" />
      <div className="flex flex-wrap gap-2">
        <Button disabled={download.isPending} onClick={() => download.mutate()}>
          <Download /> Download my data
        </Button>
        {!demo && (
          <>
            <Confirm
              title="Sign out everywhere?"
              description="This ends your session on every device, including this one. Other devices may keep access for up to 15 minutes."
              action="Sign out everywhere"
              onConfirm={() => everywhere.mutate()}
              trigger={<Button>Sign out everywhere</Button>}
            />
            <Confirm
              title="Delete your account?"
              description="This permanently deletes your profile, portfolios, watchlist and summaries, and signs you out everywhere. It can't be undone."
              action="Delete my account"
              onConfirm={() => remove.mutate()}
              trigger={
                <Button variant="danger">
                  <Trash2 /> Delete my account
                </Button>
              }
            />
          </>
        )}
      </div>
    </Card>
  )
}

export default function Settings() {
  const { user, signedIn } = useAuth()
  const { theme, setTheme } = useTheme()
  const [params, setParams] = useSearchParams()
  const save = useMutation({
    mutationFn: api.updateMe,
    onSuccess: (u) => {
      signedIn(u)
      toast.success('Saved')
    },
    onError: (e) => toast.error(e.message),
  })

  useEffect(() => {
    const [linked, error] = [params.get('linked'), params.get('error')]
    if (linked) toast.success(`${NAMES[linked] ?? 'Account'} connected`, { id: 'link' })
    if (error) toast.error(LINK_ERRORS[error] ?? "Connecting that account didn't work. Please try again.", { id: 'link' })
    if (linked || error) setParams({}, { replace: true })
  }, [params, setParams])

  if (!user) return null
  const demo = user.role === 'demo'
  return (
    <div className="grid max-w-2xl gap-4">
      <h1 className="text-xl font-semibold">Settings</h1>
      <Card className="flex items-center gap-4">
        {user.avatar_url ? (
          <img src={user.avatar_url} alt="" referrerPolicy="no-referrer" className="size-14 rounded-full" />
        ) : (
          <span aria-hidden className="bg-accent text-on-accent grid size-14 place-items-center rounded-full text-xl font-semibold">
            {(user.name ?? user.email)[0].toUpperCase()}
          </span>
        )}
        <div className="min-w-0">
          <h2 className="font-semibold">{user.name ?? 'Your profile'}</h2>
          <p className="text-muted text-sm break-words">{demo ? 'Shared demo account, read-only' : user.email}</p>
        </div>
      </Card>
      <Card>
        <CardHeader title="Preferences" />
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <p className="mb-1 text-sm font-medium">Theme</p>
            <Segmented
              label="Theme"
              value={theme}
              onChange={setTheme}
              options={[
                ['light', 'Light'],
                ['dark', 'Dark'],
              ]}
            />
          </div>
          {!demo && (
            <Field label="Currency for new portfolios">
              {(a) => (
                <Select {...a} value={user.default_currency} disabled={save.isPending} onChange={(e) => save.mutate(e.target.value as Currency)}>
                  <option value="USD">US dollar (USD)</option>
                  <option value="INR">Indian rupee (INR)</option>
                </Select>
              )}
            </Field>
          )}
        </div>
      </Card>
      {!demo && <ConnectedAccounts user={user} />}
      <YourData demo={demo} />
    </div>
  )
}
