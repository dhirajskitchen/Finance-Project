import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, Pie, PieChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Currency, RiskReport, VarMethod } from '@/api/types'
import { day, money, moneyCompact, pct, signed } from '@/lib/format'
import { niceTicks } from '@/lib/utils'
import { AXIS, CATEGORICAL, CURSOR, GRID, TooltipBox } from './common'

export function ValueChart({ data, currency }: { data: { date: string; value: number }[]; currency: Currency }) {
  return (
    <div role="img" aria-label="Portfolio value over the past year">
      <ResponsiveContainer width="100%" height={260}>
        <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid {...GRID} />
          <XAxis dataKey="date" {...AXIS} minTickGap={56} tickFormatter={(d: string) => day(d)} />
          <YAxis domain={['auto', 'auto']} width={64} {...AXIS} axisLine={false} tickFormatter={(v: number) => moneyCompact(v, currency)} />
          <Tooltip
            cursor={CURSOR}
            isAnimationActive={false}
            content={({ active, payload }) => {
              const p = payload?.[0]?.payload as { date: string; value: number } | undefined
              return active && p ? <TooltipBox title={day(p.date)} rows={[['Value', money(p.value, currency)]]} /> : null
            }}
          />
          <Line dataKey="value" stroke="var(--c1)" strokeWidth={2} dot={false} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

/** At most six slices plus "Other"; the legend prints every share, so colour is never needed to read it. */
export function AllocationDonut({ items }: { items: { ticker: string; weight: number }[] }) {
  const sorted = [...items].sort((a, b) => b.weight - a.weight)
  const shown = sorted.length > 7 ? sorted.slice(0, 6) : sorted
  const rest = sorted.slice(shown.length).reduce((s, i) => s + i.weight, 0)
  const slices = [
    ...shown.map((s, i) => ({ ...s, color: CATEGORICAL[i] })),
    ...(rest > 0 ? [{ ticker: `${sorted.length - shown.length} others`, weight: rest, color: 'var(--c-other)' }] : []),
  ]
  return (
    <div className="flex flex-wrap items-center justify-center gap-5">
      <div className="size-44 shrink-0" aria-hidden>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={slices} dataKey="weight" nameKey="ticker" innerRadius="62%" outerRadius="100%" stroke="var(--surface)" strokeWidth={2} startAngle={90} endAngle={-270} isAnimationActive={false}>
              {slices.map((s) => (
                <Cell key={s.ticker} fill={s.color} />
              ))}
            </Pie>
            <Tooltip
              isAnimationActive={false}
              content={({ active, payload }) => {
                const s = payload?.[0]?.payload as { ticker: string; weight: number } | undefined
                return active && s ? <TooltipBox title={s.ticker} rows={[['Share', pct(s.weight)]]} /> : null
              }}
            />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <ul className="grid min-w-36 flex-1 gap-1.5 text-sm">
        {slices.map((s) => (
          <li key={s.ticker} className="flex items-center gap-2">
            <span aria-hidden className="size-2.5 rounded-sm" style={{ background: s.color }} />
            <span className="flex-1">{s.ticker}</span>
            <span className="tabular-nums">{pct(s.weight)}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

export function VarHistogram({ risk, method, currency }: { risk: RiskReport; method: VarMethod; currency: Currency }) {
  const v95 = risk.var[method]['95'].amount
  const v99 = risk.var[method]['99'].amount
  const total = risk.histogram.reduce((s, b) => s + b.count, 0)
  const data = risk.histogram.map((b) => ({ ...b, mid: (b.from + b.to) / 2, share: b.count / total }))
  const lo = Math.min(data[0].from, -v99 * 1.05)
  const label = (text: string, position: 'insideTopRight' | 'insideTopLeft', dy = 0) => ({
    value: text,
    position,
    fill: 'var(--muted)',
    fontSize: 12,
    dy,
  })
  return (
    <div role="img" aria-label={`Distribution of one-day gains and losses. 95% VaR ${money(v95, currency)}, 99% VaR ${money(v99, currency)}.`}>
      <ResponsiveContainer width="100%" height={280}>
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} barCategoryGap={1}>
          <CartesianGrid {...GRID} />
          <XAxis type="number" dataKey="mid" domain={[lo, data[data.length - 1].to]} {...AXIS} ticks={niceTicks(lo, data[data.length - 1].to)} tickFormatter={(v: number) => moneyCompact(v, currency)} />
          <YAxis ticks={niceTicks(0, Math.max(...data.map((b) => b.share)), 4)} width={44} {...AXIS} axisLine={false} tickFormatter={(v: number) => pct(v, 0)} />
          <Tooltip
            cursor={{ fill: 'var(--sunken)' }}
            isAnimationActive={false}
            content={({ active, payload }) => {
              const b = payload?.[0]?.payload as (typeof data)[number] | undefined
              return active && b ? (
                <TooltipBox title={`${money(b.from, currency)} to ${money(b.to, currency)}`} rows={[['Share of days', pct(b.share)]]} />
              ) : null
            }}
          />
          <Bar dataKey="share" isAnimationActive={false}>
            {data.map((b) => (
              <Cell key={b.mid} fill={b.to <= -v95 ? 'var(--down)' : 'var(--c1)'} />
            ))}
          </Bar>
          <ReferenceLine x={-v95} stroke="var(--muted)" strokeWidth={1.5} strokeDasharray="6 4" label={label('95% VaR', 'insideTopLeft')} />
          <ReferenceLine x={-v99} stroke="var(--muted)" strokeWidth={1.5} strokeDasharray="6 4" label={label('99% VaR', 'insideTopRight', 18)} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

/** Blue for moving together, orange for opposite, grey for no link. Each cell prints its number. */
export function CorrelationHeatmap({ tickers, matrix }: { tickers: string[]; matrix: number[][] }) {
  const fill = (v: number) => `color-mix(in oklab, var(${v >= 0 ? '--up' : '--down'}) ${Math.round(Math.abs(v) * 70)}%, var(--sunken))`
  const short = (t: string) => t.replace(/\.(NS|BO)$/, '')
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Correlation matrix">
      <table className="border-separate border-spacing-0.5 text-center text-xs tabular-nums">
        <caption className="sr-only">Correlation of daily returns between holdings</caption>
        <thead>
          <tr>
            <td />
            {tickers.map((t) => (
              <th key={t} scope="col" className="text-muted px-1 pb-1 font-medium">
                {short(t)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {tickers.map((a, i) => (
            <tr key={a}>
              <th scope="row" className="text-muted bg-surface sticky left-0 pr-2 text-right font-medium">
                {short(a)}
              </th>
              {tickers.map((b, j) => (
                <td
                  key={b}
                  title={i === j ? a : `${a} and ${b}: ${signed(matrix[i][j])}`}
                  className="h-9 min-w-12 rounded"
                  style={{ background: i === j ? 'transparent' : fill(matrix[i][j]) }}
                >
                  {i === j ? '–' : signed(matrix[i][j])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export const Sparkline = ({ values }: { values: number[] }) =>
  values.length < 2 ? (
    <span className="text-muted">–</span>
  ) : (
    <div className="h-8 w-24 max-md:ml-auto" role="img" aria-label={`Last ${values.length} sessions: ${values[values.length - 1] >= values[0] ? 'up' : 'down'} overall`}>
      <LineChart width={96} height={32} data={values.map((v) => ({ v }))} margin={{ top: 3, bottom: 3, left: 2, right: 2 }}>
        <YAxis hide domain={['dataMin', 'dataMax']} />
        <Line dataKey="v" stroke="var(--c1)" strokeWidth={1.5} dot={false} isAnimationActive={false} />
      </LineChart>
    </div>
  )
