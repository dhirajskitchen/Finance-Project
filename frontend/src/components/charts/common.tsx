import { Table2 } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Card, CardHeader } from '@/components/ui/card'
import { Button } from '@/components/ui/button'

export const AXIS = { tick: { fill: 'var(--muted)', fontSize: 12 }, stroke: 'var(--axis)', tickLine: false } as const
export const GRID = { stroke: 'var(--line)', vertical: false } as const
export const CURSOR = { stroke: 'var(--axis)' } as const
export const CATEGORICAL = ['var(--c1)', 'var(--c2)', 'var(--c3)', 'var(--c4)', 'var(--c5)', 'var(--c6)', 'var(--c7)']

/** The plain table behind a chart: the non-visual route to the same numbers. */
export interface ChartData {
  columns: string[]
  rows: (string | number)[][]
}

interface ChartCardProps {
  title: ReactNode
  hint?: ReactNode
  controls?: ReactNode
  table: ChartData
  children: ReactNode
  className?: string
}

export function ChartCard({ title, hint, controls, table, children, className }: ChartCardProps) {
  const [asTable, setAsTable] = useState(false)
  return (
    <Card className={className}>
      <CardHeader title={title} hint={hint}>
        <div className="flex flex-wrap items-center gap-2">
          {controls}
          <Button size="sm" variant="ghost" aria-pressed={asTable} onClick={() => setAsTable(!asTable)}>
            <Table2 /> {asTable ? 'Chart' : 'Table'}
          </Button>
        </div>
      </CardHeader>
      {asTable ? (
        <div className="max-h-96 overflow-auto" tabIndex={0} role="region" aria-label="Chart data">
          <table className="w-full text-sm">
            <thead className="bg-surface sticky top-0">
              <tr className="border-line border-b">
                {table.columns.map((c, i) => (
                  <th key={c} scope="col" className={`text-muted px-2 py-1.5 font-medium ${i ? 'text-right' : 'text-left'}`}>
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {table.rows.map((r, i) => (
                <tr key={i} className="border-line border-b last:border-0">
                  {r.map((v, j) => (
                    <td key={j} className={`px-2 py-1.5 ${j ? 'text-right tabular-nums' : ''}`}>
                      {v}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        children
      )}
    </Card>
  )
}

export const TooltipBox = ({ title, rows }: { title: ReactNode; rows: [label: ReactNode, value: ReactNode][] }) => (
  <div className="border-line bg-surface rounded-lg border px-3 py-2 text-sm shadow-lg">
    <p className="mb-1 font-medium">{title}</p>
    <dl className="grid grid-cols-[auto_auto] gap-x-4 gap-y-0.5">
      {rows.map(([k, v], i) => (
        <div key={i} className="contents">
          <dt className="text-muted">{k}</dt>
          <dd className="text-right tabular-nums">{v}</dd>
        </div>
      ))}
    </dl>
  </div>
)

export const Swatch = ({ color, line, children }: { color: string; line?: boolean; children: ReactNode }) => (
  <span className="text-muted inline-flex items-center gap-1.5 text-sm">
    <span aria-hidden className={line ? 'h-0.5 w-4 rounded' : 'size-2.5 rounded-sm'} style={{ background: color }} />
    {children}
  </span>
)

interface HBar {
  label: ReactNode
  key: string
  value: number
  text: string
  detail?: ReactNode
}

/** Ranked horizontal bars. Plain HTML: labels wrap, and every value is printed. */
export function HBars({ bars, max, color = 'var(--c1)' }: { bars: HBar[]; max?: number; color?: string }) {
  const top = max ?? Math.max(...bars.map((b) => Math.abs(b.value)), 1e-9)
  return (
    <ul className="grid gap-3">
      {bars.map((b) => (
        <li key={b.key} className="text-sm">
          <div className="mb-1 flex justify-between gap-3">
            <span>{b.label}</span>
            <span className="tabular-nums">{b.text}</span>
          </div>
          <div className="bg-sunken h-2.5 rounded-r" aria-hidden>
            <div
              className="h-full rounded-r"
              style={{ width: `${(Math.max(0, b.value) / top) * 100}%`, background: color }}
            />
          </div>
          {b.detail && <p className="text-muted mt-1">{b.detail}</p>}
        </li>
      ))}
    </ul>
  )
}
