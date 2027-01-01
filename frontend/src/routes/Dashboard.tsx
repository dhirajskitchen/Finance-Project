import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '@/api/client'
import { useHistory, useOverview, usePortfolios, useRisk } from '@/api/hooks'
import type { Action, Overview, Portfolio } from '@/api/types'
import { useAuth, useCan } from '@/auth/store'
import { KpiCard } from '@/components/cards/KpiCard'
import { ChartCard } from '@/components/charts/common'
import { AllocationDonut, ValueChart } from '@/components/charts/portfolio'
import { PortfolioDialog } from '@/components/forms/dialogs'
import { Delta } from '@/components/signal'
import { EmptyState, ErrorState, Loading, QueryView, StaleBanner } from '@/components/states'
import SummaryPanel from '@/components/summary/SummaryPanel'
import SignalsTable from '@/components/tables/SignalsTable'
import { Button } from '@/components/ui/button'
import { Card, CardHeader } from '@/components/ui/card'
import { Select } from '@/components/ui/form'
import { Skeleton, Term } from '@/components/ui/misc'
import { day, money, pct, signedMoney, signedPct } from '@/lib/format'

export function FirstPortfolio() {
  const navigate = useNavigate()
  const can = useCan('portfolio:write')
  const currency = useAuth((s) => s.user?.default_currency ?? 'USD')
  const [open, setOpen] = useState(false)
  const sample = useMutation({ mutationFn: api.createSample, onSuccess: (p) => navigate(`/portfolios/${p.id}`) })
  return (
    <Card>
      <EmptyState
        title="Create your first portfolio"
        action={
          can && (
            <>
              <Button variant="primary" onClick={() => setOpen(true)}>
                New portfolio
              </Button>
              <Button disabled={sample.isPending} onClick={() => sample.mutate()}>
                Load a sample portfolio
              </Button>
            </>
          )
        }
      >
        Add the stocks you own to see their risk, signals and news in one place. Or start with a sample and change it.
      </EmptyState>
      {sample.isError && <ErrorState error={sample.error} />}
      <PortfolioDialog open={open} onOpenChange={setOpen} defaultCurrency={currency} onDone={(p) => navigate(`/portfolios/${p.id}`)} />
    </Card>
  )
}

function Kpis({ o }: { o: Overview }) {
  const risk = useRisk(o.id)
  const cur = o.base_currency
  const counts = o.positions.reduce<Record<Action, number>>(
    (c, p) => (p.signal ? { ...c, [p.signal.action]: c[p.signal.action] + 1 } : c),
    { buy: 0, hold: 0, sell: 0 },
  )
  const r = risk.data
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <KpiCard
        label="Portfolio value"
        value={money(o.total_value, cur, 0)}
        note={
          <Delta value={o.day_change}>
            {signedMoney(o.day_change, cur)} ({signedPct(o.day_change_pct)}) latest session
          </Delta>
        }
      />
      <KpiCard
        label={<Term k="var">1-day VaR (95%)</Term>}
        value={
          r?.available ? (
            money(r.var.historical['95'].amount, cur, 0)
          ) : risk.isPending ? (
            <Skeleton className="h-8 w-24" />
          ) : (
            <span className="text-muted text-base font-normal">{r ? 'Not enough history' : 'Unavailable'}</span>
          )
        }
        note={r?.available && `${pct(r.var.historical['95'].pct, 2)} of the value`}
      />
      <KpiCard
        label={<Term k="concentration">Largest holding</Term>}
        value={r ? pct(r.concentration.largest_share, 0) : '–'}
        note={r?.concentration.largest_ticker}
      />
      <KpiCard label="Signals" value={`${counts.buy} buy`} note={`${counts.hold} hold, ${counts.sell} sell`} />
    </div>
  )
}

function PortfolioView({ id }: { id: number }) {
  const overview = useOverview(id)
  const history = useHistory(id)
  return (
    <QueryView query={overview} loading={<Loading className="h-[32rem]" />}>
      {(o) =>
        o.positions.length === 0 ? (
          <Card>
            <EmptyState
              title={`${o.name} has no holdings yet`}
              action={
                <Button asChild variant="primary">
                  <Link to={`/portfolios/${id}`}>Add your first holding</Link>
                </Button>
              }
            />
          </Card>
        ) : (
          <div className="grid gap-4">
            {o.stale && <StaleBanner asOf={o.as_of} />}
            <Kpis o={o} />
            <div className="grid gap-4 lg:grid-cols-[3fr_2fr]">
              <ChartCard
                title="Value over time"
                hint="What today's holdings were worth over the past year"
                table={{
                  columns: ['Date', 'Value'],
                  rows: [...(history.data ?? [])].reverse().map((h) => [day(h.date), money(h.value, o.base_currency)]),
                }}
              >
                <QueryView query={history} loading={<Loading className="h-64" />}>
                  {(h) =>
                    h.length < 2 ? (
                      <EmptyState title="Not enough shared history yet" />
                    ) : (
                      <ValueChart data={h} currency={o.base_currency} />
                    )
                  }
                </QueryView>
              </ChartCard>
              <Card>
                <CardHeader title="Allocation" />
                <AllocationDonut items={o.positions.flatMap((p) => (p.weight === null ? [] : [{ ticker: p.ticker, weight: p.weight }]))} />
              </Card>
            </div>
            <Card>
              <CardHeader title="Latest signals on your holdings" hint="A statistical model's view of the next 5 trading days. Not financial advice." />
              <SignalsTable rows={o.positions} />
            </Card>
            <SummaryPanel key={id} portfolioId={id} />
          </div>
        )
      }
    </QueryView>
  )
}

function Chosen({ portfolios }: { portfolios: Portfolio[] }) {
  const [id, setId] = useState(portfolios[0].id)
  const current = portfolios.find((p) => p.id === id) ?? portfolios[0]
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-semibold">Dashboard</h1>
        <div className="flex items-center gap-2">
          {portfolios.length > 1 && (
            <Select aria-label="Portfolio" className="w-auto max-w-56" value={current.id} onChange={(e) => setId(Number(e.target.value))}>
              {portfolios.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
          )}
          <Button asChild>
            <Link to={`/portfolios/${current.id}`}>Open portfolio</Link>
          </Button>
        </div>
      </div>
      <PortfolioView id={current.id} />
    </>
  )
}

export default function Dashboard() {
  const portfolios = usePortfolios()
  return (
    <QueryView query={portfolios} loading={<Loading className="h-[36rem]" />}>
      {(list) =>
        list.length === 0 ? (
          <>
            <h1 className="mb-4 text-xl font-semibold">Dashboard</h1>
            <FirstPortfolio />
          </>
        ) : (
          <Chosen portfolios={list} />
        )
      }
    </QueryView>
  )
}
