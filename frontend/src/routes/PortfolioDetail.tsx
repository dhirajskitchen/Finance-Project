import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Pencil, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { api } from '@/api/client'
import { useDeleteHolding, useOverview, useRefreshPortfolio } from '@/api/hooks'
import type { Overview, Position } from '@/api/types'
import { useCan } from '@/auth/store'
import { AddHoldingDialog, EditHoldingDialog, PortfolioDialog } from '@/components/forms/dialogs'
import { Delta, SignalBadge } from '@/components/signal'
import { EmptyState, Loading, QueryView, StaleBanner } from '@/components/states'
import SummaryPanel from '@/components/summary/SummaryPanel'
import { DataTable } from '@/components/table'
import SignalsTable from '@/components/tables/SignalsTable'
import { Button } from '@/components/ui/button'
import { Card, CardHeader } from '@/components/ui/card'
import { Confirm } from '@/components/ui/dialog'
import { TabList, TabPanel, Tabs, Term } from '@/components/ui/misc'
import { money, pct, signedMoney, signedPct } from '@/lib/format'
import RiskTab from './RiskTab'

const TABS: [string, string][] = [
  ['holdings', 'Holdings'],
  ['risk', 'Risk'],
  ['signals', 'Signals'],
  ['summary', 'Summary'],
]

function HoldingsTab({ o, onAdd }: { o: Overview; onAdd: () => void }) {
  const can = useCan('portfolio:write')
  const [editing, setEditing] = useState<Position | null>(null)
  const remove = useDeleteHolding(o.id)
  const cur = o.base_currency
  const waiting = <span className="text-muted">Loading data…</span>
  return (
    <Card>
      <DataTable
        caption={`Holdings in ${o.name}`}
        rows={o.positions}
        rowKey={(p) => p.id}
        initialSort={{ key: 'value', desc: true }}
        columns={[
          {
            key: 'ticker',
            header: 'Stock',
            label: 'Stock',
            sort: (p) => p.ticker,
            cell: (p) => (
              <>
                <Link to={`/stocks/${p.ticker}`} className="font-semibold hover:underline">
                  {p.ticker}
                </Link>
                <p className="text-muted max-w-44 truncate">{p.name}</p>
              </>
            ),
          },
          { key: 'qty', header: 'Quantity', label: 'Quantity', right: true, cell: (p) => p.quantity.toLocaleString('en-US') },
          { key: 'avg', header: 'Avg cost', label: 'Average cost', right: true, cell: (p) => money(p.avg_price, cur, 2) },
          {
            key: 'price',
            header: 'Last price',
            label: 'Last price',
            right: true,
            cell: (p) =>
              p.price === null ? (
                waiting
              ) : (
                <>
                  {money(p.price, cur, 2)}
                  <br />
                  <Delta value={p.day_change_pct} />
                </>
              ),
          },
          { key: 'value', header: 'Value', label: 'Value', right: true, sort: (p) => p.value, cell: (p) => money(p.value, cur) },
          { key: 'weight', header: 'Weight', label: 'Weight', right: true, sort: (p) => p.weight, cell: (p) => pct(p.weight) },
          {
            key: 'pnl',
            header: <Term k="pnl">P&amp;L</Term>,
            label: 'P&L',
            right: true,
            sort: (p) => p.pnl,
            cell: (p) => (
              <Delta value={p.pnl}>
                {signedMoney(p.pnl, cur)}
                <br />
                {signedPct(p.pnl_pct, 1)}
              </Delta>
            ),
          },
          {
            key: 'signal',
            header: 'Signal',
            label: 'Signal',
            cell: (p) => (p.signal ? <SignalBadge action={p.signal.action} /> : <span className="text-muted">–</span>),
          },
          ...(can
            ? [
                {
                  key: 'actions',
                  header: <span className="sr-only">Actions</span>,
                  label: '',
                  cell: (p: Position) => (
                    <div className="flex justify-end">
                      <Button variant="ghost" size="icon" aria-label={`Edit ${p.ticker}`} onClick={() => setEditing(p)}>
                        <Pencil />
                      </Button>
                      <Confirm
                        title={`Remove ${p.ticker}?`}
                        description="It will be taken out of this portfolio. You can add it again later."
                        action="Remove"
                        onConfirm={() => remove.mutate(p.id)}
                        trigger={
                          <Button variant="ghost" size="icon" aria-label={`Remove ${p.ticker}`}>
                            <Trash2 />
                          </Button>
                        }
                      />
                    </div>
                  ),
                },
              ]
            : []),
        ]}
      />
      {o.positions.length === 0 && (
        <EmptyState
          title="No holdings yet"
          action={
            can && (
              <Button variant="primary" onClick={onAdd}>
                <Plus /> Add your first holding
              </Button>
            )
          }
        >
          Search for a US or Indian stock, then enter how many shares you own and what you paid.
        </EmptyState>
      )}
      {editing && <EditHoldingDialog portfolioId={o.id} position={editing} onClose={() => setEditing(null)} />}
    </Card>
  )
}

function Detail({ o }: { o: Overview }) {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const can = useCan('portfolio:write')
  const refresh = useRefreshPortfolio(o.id)
  const [params, setParams] = useSearchParams()
  const [adding, setAdding] = useState(false)
  const [renaming, setRenaming] = useState(false)
  const del = useMutation({
    mutationFn: () => api.deletePortfolio(o.id),
    onSuccess: () => {
      qc.removeQueries({ queryKey: ['portfolio', o.id] })
      void qc.invalidateQueries({ queryKey: ['portfolios'] })
      toast.success(`${o.name} deleted`)
      navigate('/portfolios')
    },
    onError: (e) => toast.error(e.message),
  })
  const tab = params.get('tab')
  const empty = o.positions.length === 0
  const nothing = (what: string) => (
    <Card>
      <EmptyState title={`No ${what} yet`}>Add a holding to see {what}.</EmptyState>
    </Card>
  )
  return (
    <>
      <Link to="/portfolios" className="text-muted hover:text-ink mb-2 inline-flex items-center gap-1 text-sm">
        <ArrowLeft className="size-4" aria-hidden /> Portfolios
      </Link>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold break-words">{o.name}</h1>
          {!empty && (
            <p className="mt-1">
              <span className="text-2xl font-semibold tracking-tight">{money(o.total_value, o.base_currency, 0)}</span>{' '}
              <Delta value={o.pnl}>{signedMoney(o.pnl, o.base_currency)} overall</Delta>
            </p>
          )}
        </div>
        {can && (
          <div className="flex gap-2">
            <Button variant="primary" onClick={() => setAdding(true)}>
              <Plus /> Add holding
            </Button>
            <Button size="icon" aria-label="Rename portfolio" onClick={() => setRenaming(true)}>
              <Pencil />
            </Button>
            <Confirm
              title={`Delete ${o.name}?`}
              description="This permanently removes the portfolio, its holdings and its summaries."
              action="Delete portfolio"
              onConfirm={() => del.mutate()}
              trigger={
                <Button size="icon" aria-label="Delete portfolio" disabled={del.isPending}>
                  <Trash2 />
                </Button>
              }
            />
          </div>
        )}
      </div>
      {o.stale && (
        <div className="mb-4">
          <StaleBanner asOf={o.as_of} />
        </div>
      )}
      <Tabs value={TABS.some(([t]) => t === tab) ? tab! : 'holdings'} onValueChange={(t) => setParams({ tab: t }, { replace: true })}>
        <TabList tabs={TABS} label="Portfolio sections" />
        <TabPanel value="holdings">
          <HoldingsTab o={o} onAdd={() => setAdding(true)} />
        </TabPanel>
        <TabPanel value="risk">{empty ? nothing('risk figures') : <RiskTab id={o.id} currency={o.base_currency} />}</TabPanel>
        <TabPanel value="signals">
          {empty ? (
            nothing('signals')
          ) : (
            <Card>
              <CardHeader title="Signals for your holdings" hint="A statistical model's view of the next 5 trading days. Not financial advice." />
              <SignalsTable rows={o.positions} drivers={2} />
            </Card>
          )}
        </TabPanel>
        <TabPanel value="summary">
          <SummaryPanel portfolioId={o.id} empty={empty} />
        </TabPanel>
      </Tabs>
      {adding && <AddHoldingDialog open onOpenChange={setAdding} portfolioId={o.id} currency={o.base_currency} />}
      <PortfolioDialog
        open={renaming}
        onOpenChange={setRenaming}
        defaultCurrency={o.base_currency}
        rename={{ id: o.id, name: o.name }}
        onDone={() => void refresh()}
      />
    </>
  )
}

export default function PortfolioDetail() {
  const id = Number(useParams().id)
  const overview = useOverview(Number.isInteger(id) ? id : -1)
  return (
    <QueryView
      query={overview}
      loading={<Loading className="h-96" />}
      missing={
        <EmptyState
          title="Portfolio not found"
          action={
            <Button asChild>
              <Link to="/portfolios">Back to portfolios</Link>
            </Button>
          }
        >
          It may have been deleted.
        </EmptyState>
      }
    >
      {(o) => <Detail o={o} />}
    </QueryView>
  )
}
