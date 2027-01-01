import { Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useToggleWatch, useWatchlist } from '@/api/hooks'
import type { Action, WatchRow } from '@/api/types'
import { useCan } from '@/auth/store'
import { Sparkline } from '@/components/charts/portfolio'
import TickerSearch from '@/components/forms/TickerSearch'
import { Delta, SentimentArrow, SignalBadge } from '@/components/signal'
import { EmptyState, QueryView } from '@/components/states'
import { DataTable } from '@/components/table'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/form'
import { Segmented, Term } from '@/components/ui/misc'
import { money, pct } from '@/lib/format'

const ORDER = { buy: 2, hold: 1, sell: 0 }

export default function Watchlist() {
  const list = useWatchlist()
  const can = useCan('portfolio:write')
  const toggle = useToggleWatch()
  const [text, setText] = useState('')
  const [signal, setSignal] = useState<Action | 'all'>('all')
  const matches = (r: WatchRow) =>
    (signal === 'all' || r.signal?.action === signal) && `${r.ticker} ${r.name}`.toLowerCase().includes(text.trim().toLowerCase())
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-semibold">Watchlist</h1>
        {can && (
          <div className="w-full sm:w-72">
            <TickerSearch label="Add a stock to your watchlist" placeholder="Add a stock…" clearOnSelect onSelect={(r) => toggle.mutate({ item: r, on: true })} />
          </div>
        )}
      </div>
      <Card>
        <QueryView query={list}>
          {(rows) => {
            if (rows.length === 0) {
              return <EmptyState title="Nothing on your watchlist">{can && 'Use the search above to follow a stock without owning it.'}</EmptyState>
            }
            const shown = rows.filter(matches)
            return (
              <>
                <div className="mb-3 flex flex-wrap gap-2">
                  <Input aria-label="Filter by name" placeholder="Filter…" className="w-44" value={text} onChange={(e) => setText(e.target.value)} />
                  <Segmented
                    label="Filter by signal"
                    value={signal}
                    onChange={setSignal}
                    options={[
                      ['all', 'All'],
                      ['buy', 'Buy'],
                      ['hold', 'Hold'],
                      ['sell', 'Sell'],
                    ]}
                  />
                </div>
                <DataTable
                  caption="Watched stocks"
                  rows={shown}
                  rowKey={(r) => r.ticker}
                  columns={[
                    {
                      key: 'ticker',
                      header: 'Stock',
                      label: 'Stock',
                      sort: (r) => r.ticker,
                      cell: (r) => (
                        <>
                          <Link to={`/stocks/${r.ticker}`} className="font-semibold hover:underline">
                            {r.ticker}
                          </Link>
                          <p className="text-muted max-w-48 truncate">{r.name}</p>
                        </>
                      ),
                    },
                    { key: 'spark', header: 'Last 30 sessions', label: 'Last 30 sessions', cell: (r) => <Sparkline values={r.sparkline} /> },
                    {
                      key: 'price',
                      header: 'Last price',
                      label: 'Last price',
                      right: true,
                      cell: (r) => (r.price === null ? <span className="text-muted">Loading data…</span> : money(r.price, r.currency, 2)),
                    },
                    { key: 'day', header: 'Day change', label: 'Day change', right: true, sort: (r) => r.day_change_pct, cell: (r) => <Delta value={r.day_change_pct} /> },
                    {
                      key: 'signal',
                      header: 'Signal',
                      label: 'Signal',
                      sort: (r) => (r.signal ? ORDER[r.signal.action] : null),
                      cell: (r) =>
                        r.signal ? (
                          <>
                            <SignalBadge action={r.signal.action} /> <span className="text-muted tabular-nums">{pct(r.signal.probability, 0)}</span>
                          </>
                        ) : (
                          <span className="text-muted">Not computed yet</span>
                        ),
                    },
                    {
                      key: 'news',
                      header: <Term k="sentiment">News tone</Term>,
                      label: 'News tone',
                      sort: (r) => r.sentiment?.score ?? null,
                      cell: (r) => <SentimentArrow sentiment={r.sentiment} />,
                    },
                    ...(can
                      ? [
                          {
                            key: 'actions',
                            header: <span className="sr-only">Actions</span>,
                            label: '',
                            cell: (r: WatchRow) => (
                              <div className="text-right">
                                <Button
                                  variant="ghost"
                                  size="icon"
                                  aria-label={`Stop watching ${r.ticker}`}
                                  onClick={() => toggle.mutate({ item: { ...r, symbol: r.ticker }, on: false })}
                                >
                                  <Trash2 />
                                </Button>
                              </div>
                            ),
                          },
                        ]
                      : []),
                  ]}
                />
                {shown.length === 0 && <p className="text-muted py-6 text-center">No stock matches these filters.</p>}
              </>
            )
          }}
        </QueryView>
      </Card>
    </>
  )
}
