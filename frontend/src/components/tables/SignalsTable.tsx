import { Link } from 'react-router-dom'
import type { MarketRow } from '@/api/types'
import { SentimentArrow, SignalBadge } from '@/components/signal'
import { DataTable } from '@/components/table'
import { Term } from '@/components/ui/misc'
import { pct } from '@/lib/format'

/** Sorted by the model's confidence unless the reader picks another column. */
export default function SignalsTable({ rows, drivers = 1 }: { rows: MarketRow[]; drivers?: 1 | 2 }) {
  return (
    <DataTable
      caption="Model signals for your holdings"
      rows={rows}
      rowKey={(r) => r.ticker}
      initialSort={{ key: 'p', desc: true }}
      columns={[
        {
          key: 'ticker',
          header: 'Stock',
          label: 'Stock',
          sort: (r) => r.ticker,
          cell: (r) => (
            <Link to={`/stocks/${r.ticker}`} className="font-semibold hover:underline">
              {r.ticker}
            </Link>
          ),
        },
        {
          key: 'signal',
          header: 'Signal',
          label: 'Signal',
          cell: (r) => (r.signal ? <SignalBadge action={r.signal.action} /> : <span className="text-muted">Not computed yet</span>),
        },
        {
          key: 'p',
          header: <Term k="probability">Probability</Term>,
          label: 'Probability',
          right: true,
          sort: (r) => r.signal?.probability ?? null,
          cell: (r) => pct(r.signal?.probability, 0),
        },
        {
          key: 'why',
          header: drivers === 1 ? 'Top driver' : 'Why',
          label: drivers === 1 ? 'Top driver' : 'Why',
          cell: (r) =>
            r.signal?.drivers.slice(0, drivers).map((d) => (
              <p key={d.feature}>
                {d.caption} <span className="text-muted">({d.shap >= 0 ? 'supports' : 'against'})</span>
              </p>
            )) ?? '–',
        },
        { key: 'news', header: <Term k="sentiment">News tone</Term>, label: 'News tone', cell: (r) => <SentimentArrow sentiment={r.sentiment} /> },
      ]}
    />
  )
}
