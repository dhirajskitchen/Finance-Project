import { Plus } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useOverview, usePortfolios, useRisk } from '@/api/hooks'
import type { Portfolio } from '@/api/types'
import { useAuth, useCan } from '@/auth/store'
import { PortfolioDialog } from '@/components/forms/dialogs'
import { Delta } from '@/components/signal'
import { Loading, QueryView } from '@/components/states'
import { Button } from '@/components/ui/button'
import { day, money, signedPct } from '@/lib/format'
import { FirstPortfolio } from './Dashboard'

function PortfolioCard({ p }: { p: Portfolio }) {
  const o = useOverview(p.holdings.length ? p.id : undefined).data
  const risk = useRisk(p.holdings.length ? p.id : undefined).data
  return (
    <li>
      <Link to={`/portfolios/${p.id}`} className="border-line bg-surface hover:border-accent grid h-full gap-3 rounded-xl border p-4">
        <div>
          <h2 className="font-semibold">{p.name}</h2>
          <p className="text-muted text-sm">
            {p.holdings.length} {p.holdings.length === 1 ? 'holding' : 'holdings'} in {p.base_currency}
          </p>
        </div>
        {o && (
          <>
            <p className="text-2xl font-semibold tracking-tight">
              {money(o.total_value, p.base_currency, 0)}{' '}
              <span className="text-sm font-normal">
                <Delta value={o.day_change_pct}>{signedPct(o.day_change_pct)}</Delta>
              </span>
            </p>
            <p className="text-muted text-sm">
              1-day VaR (95%): {risk?.available ? money(risk.var.historical['95'].amount, p.base_currency, 0) : '–'}
              <br />
              Prices as of {day(o.as_of)}
            </p>
          </>
        )}
      </Link>
    </li>
  )
}

export default function Portfolios() {
  const navigate = useNavigate()
  const portfolios = usePortfolios()
  const can = useCan('portfolio:write')
  const currency = useAuth((s) => s.user?.default_currency ?? 'USD')
  const [open, setOpen] = useState(false)
  return (
    <>
      <div className="mb-4 flex items-center justify-between gap-3">
        <h1 className="text-xl font-semibold">Portfolios</h1>
        {can && (
          <Button variant="primary" onClick={() => setOpen(true)}>
            <Plus /> New portfolio
          </Button>
        )}
      </div>
      <QueryView query={portfolios} loading={<Loading className="h-48" />}>
        {(list) =>
          list.length === 0 ? (
            <FirstPortfolio />
          ) : (
            <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {list.map((p) => (
                <PortfolioCard key={p.id} p={p} />
              ))}
            </ul>
          )
        }
      </QueryView>
      <PortfolioDialog open={open} onOpenChange={setOpen} defaultCurrency={currency} onDone={(p) => navigate(`/portfolios/${p.id}`)} />
    </>
  )
}
