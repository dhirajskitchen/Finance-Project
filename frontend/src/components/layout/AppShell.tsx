import {
  BriefcaseBusiness,
  ChevronDown,
  Eye,
  LayoutDashboard,
  LogOut,
  Moon,
  Settings,
  ShieldCheck,
  Sun,
} from 'lucide-react'
import { DropdownMenu } from 'radix-ui'
import { Suspense } from 'react'
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { useDataFreshness } from '@/api/freshness'
import { useAuth } from '@/auth/store'
import TickerSearch from '@/components/forms/TickerSearch'
import { Loading } from '@/components/states'
import { Button } from '@/components/ui/button'
import { day } from '@/lib/format'
import { useTheme } from '@/lib/theme'
import { cn } from '@/lib/utils'

const NAV = [
  { to: '/', label: 'Dashboard', Icon: LayoutDashboard },
  { to: '/portfolios', label: 'Portfolios', Icon: BriefcaseBusiness },
  { to: '/watchlist', label: 'Watchlist', Icon: Eye },
  { to: '/settings', label: 'Settings', Icon: Settings },
]

export const Disclaimer = ({ className }: { className?: string }) => (
  <p className={cn('text-muted text-sm', className)}>
    Educational tool, not financial advice.{' '}
    <Link to="/model-card" className="underline">
      How the model works and where it fails
    </Link>
  </p>
)

export function ThemeToggle() {
  const { theme, setTheme } = useTheme()
  const next = theme === 'dark' ? 'light' : 'dark'
  return (
    <Button variant="ghost" size="icon" aria-label={`Switch to ${next} theme`} onClick={() => setTheme(next)}>
      {theme === 'dark' ? <Sun /> : <Moon />}
    </Button>
  )
}

function UserMenu() {
  const { user, signedOut } = useAuth()
  const navigate = useNavigate()
  if (!user) return null
  const signOut = async () => {
    try {
      await api.logout()
      signedOut()
    } catch {
      toast.error("Couldn't sign you out. Please try again.")
    }
  }
  const item = 'data-[highlighted]:bg-sunken flex cursor-pointer items-center gap-2 rounded-md px-2.5 py-2 text-sm outline-none'
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <Button variant="ghost" className="px-2" aria-label="Account menu">
          <span className="bg-accent text-on-accent grid size-7 place-items-center rounded-full text-sm font-semibold" aria-hidden>
            {(user.name ?? user.email)[0].toUpperCase()}
          </span>
          <ChevronDown />
        </Button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content align="end" sideOffset={6} className="border-line bg-surface z-50 min-w-52 rounded-xl border p-1.5 shadow-xl">
          <div className="px-2.5 py-2 text-sm">
            <p className="font-medium">{user.name ?? user.email}</p>
            <p className="text-muted">{user.role === 'demo' ? 'Shared demo, read-only' : user.email}</p>
          </div>
          <DropdownMenu.Item className={item} onSelect={() => navigate('/settings')}>
            <Settings className="size-4" /> Settings
          </DropdownMenu.Item>
          <DropdownMenu.Item className={item} onSelect={() => void signOut()}>
            <LogOut className="size-4" /> Sign out
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  )
}

function Nav({ bottom }: { bottom?: boolean }) {
  const isAdmin = useAuth((s) => s.user?.role === 'admin')
  const items = isAdmin ? [...NAV, { to: '/admin', label: 'Admin', Icon: ShieldCheck }] : NAV
  return (
    <nav aria-label="Main" className={bottom ? 'flex justify-around' : 'flex flex-col gap-1'}>
      {items.map(({ to, label, Icon }) => (
        <NavLink
          key={to}
          to={to}
          end={to === '/'}
          className={({ isActive }) =>
            cn(
              'text-muted hover:text-ink flex items-center rounded-lg font-medium',
              bottom ? 'flex-1 flex-col gap-0.5 py-2 text-xs' : 'gap-3 px-3 py-2 text-sm',
              isActive && (bottom ? 'text-accent' : 'bg-sunken text-ink'),
            )
          }
        >
          <Icon className={bottom ? 'size-5' : 'size-4'} aria-hidden /> {label}
        </NavLink>
      ))}
    </nav>
  )
}

export default function AppShell() {
  const navigate = useNavigate()
  const asOf = useDataFreshness()
  const demo = useAuth((s) => s.user?.role === 'demo')
  return (
    <div className="flex min-h-dvh">
      <a href="#main" className="bg-accent text-on-accent sr-only z-50 rounded-lg px-3 py-2 focus:not-sr-only focus:fixed focus:top-2 focus:left-2">
        Skip to content
      </a>
      <aside className="border-line bg-surface sticky top-0 hidden h-dvh w-56 shrink-0 flex-col border-r p-3 md:flex">
        <Link to="/" className="mb-5 flex items-center gap-2.5 px-2 pt-1.5 leading-tight font-semibold">
          <img src="/favicon.svg" alt="" className="size-7" /> Portfolio Risk &amp; Signals
        </Link>
        <Nav />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col pb-16 md:pb-0">
        <header className="border-line bg-surface sticky top-0 z-30 flex items-center gap-2 border-b px-3 py-2 sm:px-6">
          <div className="min-w-0 flex-1 md:max-w-md">
            <TickerSearch label="Search stocks" placeholder="Search stocks…" onSelect={(r) => navigate(`/stocks/${r.symbol}`)} clearOnSelect />
          </div>
          <span className="hidden flex-1 md:block" />
          {asOf && <span className="text-muted hidden text-sm whitespace-nowrap lg:inline">Data as of {day(asOf)}</span>}
          <ThemeToggle />
          <UserMenu />
        </header>
        {demo && (
          <p className="bg-sunken px-4 py-2 text-center text-sm">
            You're exploring a shared demo. Sign in with your own account to build portfolios.
          </p>
        )}
        <main id="main" tabIndex={-1} className="mx-auto w-full max-w-6xl flex-1 px-3 py-5 outline-none sm:px-6">
          <Suspense fallback={<Loading className="h-96" />}>
            <Outlet />
          </Suspense>
        </main>
        <footer className="border-line border-t px-4 py-3 text-center">
          <Disclaimer />
        </footer>
      </div>
      <div className="border-line bg-surface fixed inset-x-0 bottom-0 z-30 border-t pb-[env(safe-area-inset-bottom)] md:hidden">
        <Nav bottom />
      </div>
    </div>
  )
}
