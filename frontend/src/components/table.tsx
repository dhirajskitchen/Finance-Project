import { ArrowDown, ArrowUp, ArrowUpDown } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { cn } from '@/lib/utils'

export interface Column<R> {
  key: string
  header: ReactNode
  /** Plain-text name, used on stacked cards and for sort buttons. */
  label: string
  cell: (r: R) => ReactNode
  sort?: (r: R) => number | string | null
  right?: boolean
}

interface Props<R> {
  caption: string
  rows: R[]
  columns: Column<R>[]
  rowKey: (r: R) => string | number
  initialSort?: { key: string; desc: boolean }
}

/** A sortable table that turns into stacked cards on phones. Rows without a value always sort last. */
export function DataTable<R>({ caption, rows, columns, rowKey, initialSort }: Props<R>) {
  const [sort, setSort] = useState(initialSort)
  const by = columns.find((c) => c.key === sort?.key)?.sort
  const sorted =
    by && sort
      ? [...rows].sort((a, b) => {
          const [x, y] = [by(a), by(b)]
          if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1
          const d = typeof x === 'string' ? x.localeCompare(String(y)) : x - Number(y)
          return sort.desc ? -d : d
        })
      : rows
  return (
    <table className="w-full text-sm max-md:block">
      <caption className="sr-only">{caption}</caption>
      <thead className="max-md:sr-only">
        <tr className="border-line border-b">
          {columns.map((c) => {
            const active = sort?.key === c.key
            const Icon = active ? (sort.desc ? ArrowDown : ArrowUp) : ArrowUpDown
            return (
              <th
                key={c.key}
                scope="col"
                aria-sort={active ? (sort.desc ? 'descending' : 'ascending') : undefined}
                className={cn('text-muted px-2 py-2 text-left font-medium whitespace-nowrap', c.right && 'text-right')}
              >
                {c.header}
                {c.sort && (
                  <button
                    type="button"
                    aria-label={`Sort by ${c.label}`}
                    className={cn('ml-1 align-[-2px]', !active && 'opacity-50')}
                    onClick={() => setSort({ key: c.key, desc: active ? !sort.desc : true })}
                  >
                    <Icon className="size-3.5" aria-hidden />
                  </button>
                )}
              </th>
            )
          })}
        </tr>
      </thead>
      <tbody className="max-md:block">
        {sorted.map((r) => (
          <tr key={rowKey(r)} className="border-line border-b last:border-0 max-md:block max-md:py-2">
            {columns.map((c) => (
              <td
                key={c.key}
                className={cn(
                  'px-2 py-2.5 max-md:flex max-md:items-center max-md:justify-between max-md:gap-4 max-md:px-0 max-md:py-1',
                  c.right && 'md:text-right md:tabular-nums',
                )}
              >
                {c.label && (
                  <span className="text-muted md:hidden" aria-hidden>
                    {c.label}
                  </span>
                )}
                <div className="min-w-0 max-md:text-right">{c.cell(r)}</div>
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}
